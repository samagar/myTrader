"""Yahoo Finance via yfinance: VIX only. Any failure is None, never an exception."""
import asyncio
import logging
import math
from collections.abc import Callable
from decimal import Decimal

log = logging.getLogger(__name__)


def _fetch_closes() -> list[float]:
    import yfinance

    hist = yfinance.Ticker("^VIX").history(period="5d")
    return [float(x) for x in hist["Close"].tolist()]


class YahooProvider:
    def __init__(self, fetch: Callable[[], list[float]] | None = None) -> None:
        self._fetch = fetch or _fetch_closes

    async def get_vix(self) -> tuple[Decimal, Decimal] | None:
        """(VIX level, change from the prior close), or None if unavailable."""
        try:
            closes = await asyncio.to_thread(self._fetch)
            if len(closes) < 2 or not all(math.isfinite(c) for c in closes[-2:]):
                return None
            last, prior = Decimal(str(closes[-1])), Decimal(str(closes[-2]))
            return last, last - prior
        except Exception as exc:  # noqa: BLE001 - best effort, never raise
            log.warning("VIX fetch failed (%s)", type(exc).__name__)
            return None
