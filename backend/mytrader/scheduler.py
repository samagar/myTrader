"""When jobs run. Nothing here raises: a failed job is logged, recorded and tried again.

In market hours the portfolio syncs every 45 seconds, inside the 60-second staleness limit, and
the regime refreshes every 5 minutes. Five minutes after the close a sync runs, then close_day.
If that window is missed, the first sync of the next session closes the day instead.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Protocol

from mytrader.portfolio.calendar import NY, is_market_open, session_close, xnys

log = logging.getLogger(__name__)

SYNC_EVERY = timedelta(seconds=45)
REGIME_EVERY = timedelta(minutes=5)
CLOSE_DELAY = timedelta(minutes=5)
CLOSE_WINDOW = timedelta(minutes=30)
JOB_TIMEOUT = 120.0  # seconds; a hung provider must not stop every other job
NIGHTLY_TIMEOUT = 1800.0
MOVERS_EVERY = timedelta(minutes=5)
PREMARKET_EVERY = timedelta(minutes=15)
PREMARKET = (time(7, 0), time(9, 30))
NIGHTLY_AT = time(20, 0)
NIGHTLY_WINDOW = time(23, 0)
SCAN_SECOND = 5  # let the finished minute's bar publish first
POLL_SECONDS = 1.0
AUTOPILOT_EVERY = timedelta(seconds=60)


@dataclass(frozen=True)
class JobStatus:
    last_run: datetime
    last_ok: datetime | None
    error: str | None  # the failure's type, never its text: SQL errors can carry data


class Jobs(Protocol):
    async def tick(self) -> bool: ...

    async def refresh_regime(self) -> None: ...

    async def close_session(self, day: date) -> bool: ...

    async def follow_holdings(self) -> None: ...

    async def stop_stream(self) -> None: ...

    async def scan(self) -> None: ...

    async def movers(self) -> None: ...

    async def premarket(self) -> None: ...

    async def nightly(self) -> None: ...

    async def ensure_universe(self) -> None: ...

    async def publish(self, *kinds: str) -> None: ...


def close_due(now: datetime) -> date | None:
    """The session to close, if now is inside its window."""
    day = now.astimezone(NY).date()
    close = session_close(day)
    if close is None or not close + CLOSE_DELAY <= now < close + CLOSE_DELAY + CLOSE_WINDOW:
        return None
    return day


def _ny(now: datetime) -> tuple[date, time]:
    t = now.astimezone(NY)
    return t.date(), t.time()


def in_premarket(now: datetime) -> bool:
    day, t = _ny(now)
    return bool(xnys().is_session(day.isoformat())) and PREMARKET[0] <= t < PREMARKET[1]


def nightly_due(now: datetime) -> date | None:
    day, t = _ny(now)
    return day if xnys().is_session(day.isoformat()) and NIGHTLY_AT <= t < NIGHTLY_WINDOW else None


class Scheduler:
    def __init__(self, jobs: Jobs, clock: Callable[[], datetime]) -> None:
        self._jobs = jobs
        self._clock = clock
        self._last_run: dict[str, datetime] = {}
        self._closed: date | None = None
        self._nightly: date | None = None
        self._scanned: tuple | None = None  # the minute last scanned
        self._tasks: dict[str, asyncio.Task] = {}
        self.status: dict[str, JobStatus] = {}
        self.primed = asyncio.Event()

    async def run(self) -> None:
        try:
            await self.prime()
            while True:
                await self._run_quietly(self.run_due)
                await asyncio.sleep(POLL_SECONDS)
        finally:
            await self.cancel_tasks()

    def _spawn(self, name: str, job, timeout: float | None = None) -> None:
        """Run a slow job beside the sync loop, never two of the same at once."""
        running = self._tasks.get(name)
        if running is None or running.done():
            self._tasks[name] = asyncio.create_task(self._run(name, job, timeout))

    async def cancel_tasks(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def prime(self) -> None:
        """Fill the dashboard at startup, whatever the hour."""
        await self._run("sync", self._jobs.tick)
        await self._run("regime", self._jobs.refresh_regime)
        if is_market_open(self._clock()):
            await self._run("stream", self._jobs.follow_holdings)
        self._spawn("universe", self._jobs.ensure_universe, NIGHTLY_TIMEOUT)
        self.primed.set()

    async def sync_now(self) -> None:
        """One sync on request, whatever the hour."""
        await self._run("sync", self._jobs.tick)

    async def run_due(self) -> None:
        now = self._clock()
        autopilot = getattr(self._jobs, "autopilot_job", None)  # plans at 9:15, trades at 9:31, follows stops
        if autopilot is not None and self._due("autopilot", now, AUTOPILOT_EVERY):
            self._spawn("autopilot", autopilot, JOB_TIMEOUT)
        if is_market_open(now):
            if self._due("sync", now, SYNC_EVERY):
                await self._run("sync", self._jobs.tick)
                await self._run("stream", self._jobs.follow_holdings)
            if self._due("regime", now, REGIME_EVERY):
                await self._run("regime", self._jobs.refresh_regime)
            if self._due("movers", now, MOVERS_EVERY):
                self._spawn("movers", self._jobs.movers)
            minute = (now.hour, now.minute)
            if now.second >= SCAN_SECOND and minute != self._scanned:
                self._scanned = minute
                self._spawn("scan", self._jobs.scan)
            return
        await self._run_quietly(self._jobs.stop_stream)
        if in_premarket(now) and self._due("premarket", now, PREMARKET_EVERY):
            self._spawn("premarket", self._jobs.premarket)
        night = nightly_due(now)
        if night is not None and night != self._nightly:
            self._nightly = night
            self._spawn("nightly", self._jobs.nightly, NIGHTLY_TIMEOUT)
        day = close_due(now)
        if day is not None and day != self._closed and self._due("close", now, SYNC_EVERY):
            if await self._run("close", lambda: self._jobs.close_session(day)):
                self._closed = day

    def _due(self, name: str, now: datetime, every: timedelta) -> bool:
        last = self._last_run.get(name)
        return last is None or now - last >= every

    async def _run(
        self, name: str, job: Callable[[], Awaitable[bool | None]], timeout: float | None = None
    ) -> bool:
        started = self._clock()
        self._last_run[name] = started
        previous = self.status.get(name)
        error = None
        try:
            if await asyncio.wait_for(job(), timeout or JOB_TIMEOUT) is False:
                error = "NoData"
        except Exception as exc:  # noqa: BLE001 - includes ToolNotAllowed and database errors
            error = type(exc).__name__
            log.error("%s job failed: %s", name, error)
        last_ok = started if error is None else (previous.last_ok if previous else None)
        self.status[name] = JobStatus(started, last_ok, error)
        await self._run_quietly(lambda: self._jobs.publish("status"))
        return error is None

    async def _run_quietly(self, job: Callable[[], Awaitable[None]]) -> None:
        try:
            await job()
        except Exception as exc:  # noqa: BLE001 - the loop must keep going
            log.error("background step failed: %s", type(exc).__name__)
