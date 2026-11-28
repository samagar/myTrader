"""Alert dispatch with a rolling hourly cap, per-key cooldown and New York quiet hours.
State is in memory, which is fine for a local single-process app."""
import asyncio
import logging
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from mytrader.config import Settings

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")

Result = Literal["sent", "capped", "cooldown", "quiet", "failed"]


@dataclass(frozen=True)
class Alert:
    key: str
    title: str
    body: str
    priority: Literal["normal", "critical"] = "normal"
    scope: str | None = None  # the date, for an alert that fires once a day

    @property
    def dedupe_key(self) -> str:
        """What the cooldown tracks: key plus scope, so a new day is a new alert."""
        return self.key if self.scope is None else f"{self.key}:{self.scope}"


class AlertDispatcher:
    def __init__(self, channels: Sequence, settings: Settings, clock: Callable[[], datetime]):
        self.channels = list(channels)
        self.cfg = settings.alerts
        self.clock = clock
        self._sent: deque[datetime] = deque()  # actually-sent alerts, for the rolling cap
        self._last_by_key: dict[str, datetime] = {}
        self._lock = asyncio.Lock()  # checks and recording must be atomic across channel awaits

    def _in_quiet_hours(self, now: datetime) -> bool:
        if not (self.cfg.quiet_start and self.cfg.quiet_end):
            return False
        start = time.fromisoformat(self.cfg.quiet_start)
        end = time.fromisoformat(self.cfg.quiet_end)
        t = now.astimezone(NY).time()
        if start == end:
            return False
        if start < end:
            return start <= t < end
        return t >= start or t < end  # crosses midnight

    async def send(self, alert: Alert) -> Result:
        async with self._lock:
            return await self._send(alert)

    async def _send(self, alert: Alert) -> Result:
        now = self.clock()
        last = self._last_by_key.get(alert.dedupe_key)
        if last is not None and now - last < timedelta(minutes=self.cfg.cooldown_minutes):
            return "cooldown"
        critical = alert.priority == "critical"
        if not critical:
            if self._in_quiet_hours(now):
                return "quiet"
            while self._sent and now - self._sent[0] >= timedelta(hours=1):
                self._sent.popleft()
            if len(self._sent) >= self.cfg.max_per_hour:
                return "capped"

        delivered = False
        for channel in self.channels:
            try:
                await channel.deliver(alert)
                delivered = True
            except Exception as exc:  # one broken channel must not stop the rest
                # Type only: messages from HTTP errors can contain the ntfy topic.
                log.warning("alert channel %s failed: %s", type(channel).__name__, type(exc).__name__)
        if not delivered:
            log.error("alert %r not delivered: every channel failed", alert.key)
            return "failed"
        self._sent.append(now)
        self._last_by_key[alert.dedupe_key] = now
        return "sent"
