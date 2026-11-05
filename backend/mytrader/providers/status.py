from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from mytrader.providers.base import AuthExpired


@dataclass(frozen=True)
class SourceStatus:
    state: Literal["live", "down", "reauth"]
    last_ok: datetime | None
    detail: str | None


class StatusRegistry:
    def __init__(self) -> None:
        self._s: dict[str, SourceStatus] = {}

    def ok(self, name: str) -> None:
        self._s[name] = SourceStatus("live", datetime.now(timezone.utc), None)

    def failed(self, name: str, error: Exception) -> None:
        prev = self._s.get(name)
        state = "reauth" if isinstance(error, AuthExpired) else "down"
        self._s[name] = SourceStatus(state, prev.last_ok if prev else None, str(error))

    def snapshot(self) -> dict[str, SourceStatus]:
        return dict(self._s)
