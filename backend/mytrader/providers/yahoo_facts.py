"""Per-symbol facts from Yahoo via yfinance, cached for the day. Every field is optional and any
failure gives unknowns, never an exception."""
import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Facts:
    float_shares: Decimal | None
    short_pct: Decimal | None  # percent of float, so 19 means 19%
    next_earnings: date | None


UNKNOWN = Facts(None, None, None)


def _fetch(symbol: str) -> dict[str, Any]:
    import yfinance

    ticker = yfinance.Ticker(symbol)
    info = ticker.info
    dates = (ticker.calendar or {}).get("Earnings Date") or []
    return {
        "float": info.get("floatShares"),
        "short": info.get("shortPercentOfFloat"),
        "earnings": dates[0] if dates else None,
    }


def _number(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


class YahooFacts:
    def __init__(
        self,
        fetch: Callable[[str], dict[str, Any]] = _fetch,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._fetch = fetch
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._cache: dict[tuple[str, date], Facts] = {}

    async def get(self, symbol: str) -> Facts:
        key = (symbol, self._clock().date())
        if key not in self._cache:
            self._cache[key] = await self._load(symbol)
        return self._cache[key]

    async def _load(self, symbol: str) -> Facts:
        try:
            raw = await asyncio.to_thread(self._fetch, symbol)
        except Exception as exc:  # noqa: BLE001 - best effort, never raise
            log.warning("Facts fetch failed for %s (%s)", symbol, type(exc).__name__)
            return UNKNOWN
        short = _number(raw.get("short"))
        earnings = raw.get("earnings")
        return Facts(
            float_shares=_number(raw.get("float")),
            short_pct=None if short is None else short * 100,
            next_earnings=earnings if isinstance(earnings, date) else None,
        )
