"""When jobs run. Nothing here raises: a failed job is logged, recorded and tried again.

In market hours the portfolio syncs every 45 seconds, inside the 60-second staleness limit, and
the regime refreshes every 5 minutes. Five minutes after the close a sync runs, then close_day.
If that window is missed, the first sync of the next session closes the day instead.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from mytrader.portfolio.calendar import NY, is_market_open, session_close

log = logging.getLogger(__name__)

SYNC_EVERY = timedelta(seconds=45)
REGIME_EVERY = timedelta(minutes=5)
CLOSE_DELAY = timedelta(minutes=5)
CLOSE_WINDOW = timedelta(minutes=30)
JOB_TIMEOUT = 120.0  # seconds; a hung provider must not stop every other job
POLL_SECONDS = 1.0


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

    async def publish(self, *kinds: str) -> None: ...


def close_due(now: datetime) -> date | None:
    """The session to close, if now is inside its window."""
    day = now.astimezone(NY).date()
    close = session_close(day)
    if close is None or not close + CLOSE_DELAY <= now < close + CLOSE_DELAY + CLOSE_WINDOW:
        return None
    return day


class Scheduler:
    def __init__(self, jobs: Jobs, clock: Callable[[], datetime]) -> None:
        self._jobs = jobs
        self._clock = clock
        self._last_run: dict[str, datetime] = {}
        self._closed: date | None = None
        self.status: dict[str, JobStatus] = {}
        self.primed = asyncio.Event()

    async def run(self) -> None:
        await self.prime()
        while True:
            await self._run_quietly(self.run_due)
            await asyncio.sleep(POLL_SECONDS)

    async def prime(self) -> None:
        """Fill the dashboard at startup, whatever the hour."""
        await self._run("sync", self._jobs.tick)
        await self._run("regime", self._jobs.refresh_regime)
        if is_market_open(self._clock()):
            await self._run("stream", self._jobs.follow_holdings)
        self.primed.set()

    async def sync_now(self) -> None:
        """One sync on request, whatever the hour."""
        await self._run("sync", self._jobs.tick)

    async def run_due(self) -> None:
        now = self._clock()
        if is_market_open(now):
            if self._due("sync", now, SYNC_EVERY):
                await self._run("sync", self._jobs.tick)
                await self._run("stream", self._jobs.follow_holdings)
            if self._due("regime", now, REGIME_EVERY):
                await self._run("regime", self._jobs.refresh_regime)
            return
        await self._run_quietly(self._jobs.stop_stream)
        day = close_due(now)
        if day is not None and day != self._closed and self._due("close", now, SYNC_EVERY):
            if await self._run("close", lambda: self._jobs.close_session(day)):
                self._closed = day

    def _due(self, name: str, now: datetime, every: timedelta) -> bool:
        last = self._last_run.get(name)
        return last is None or now - last >= every

    async def _run(self, name: str, job: Callable[[], Awaitable[bool | None]]) -> bool:
        started = self._clock()
        self._last_run[name] = started
        previous = self.status.get(name)
        error = None
        try:
            if await asyncio.wait_for(job(), JOB_TIMEOUT) is False:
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
