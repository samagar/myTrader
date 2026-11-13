"""Price history for the index charts, from Yahoo Finance via yfinance. Any failure is an empty list."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone

log = logging.getLogger(__name__)

# range -> (yfinance period, interval, seconds to cache)
RANGES: dict[str, tuple[str, str, int]] = {
    "1D": ("1d", "5m", 60),
    "1W": ("5d", "30m", 300),
    "1M": ("1mo", "1d", 900),
    "3M": ("3mo", "1d", 3600),
    "6M": ("6mo", "1d", 3600),
    "1Y": ("1y", "1d", 3600),
    "5Y": ("5y", "1wk", 6 * 3600),
}
SYMBOLS = {"SPY", "QQQ", "DIA", "IWM"}


def _fetch(symbol: str, period: str, interval: str) -> list[tuple[datetime, float]]:
    import yfinance

    hist = yfinance.Ticker(symbol).history(period=period, interval=interval)
    out = []
    for ts, close in zip(hist.index, hist["Close"].tolist()):
        if close == close:  # not NaN
            out.append((ts.to_pydatetime().astimezone(timezone.utc), float(close)))
    return out


class MarketHistory:
    def __init__(self, fetch: Callable[[str, str, str], list[tuple[datetime, float]]] | None = None) -> None:
        self._fetch = fetch or _fetch
        self._cache: dict[tuple[str, str], tuple[float, list[tuple[datetime, float]]]] = {}

    async def get(self, symbol: str, rng: str) -> list[tuple[datetime, float]]:
        if symbol not in SYMBOLS or rng not in RANGES:
            return []
        period, interval, ttl = RANGES[rng]
        hit = self._cache.get((symbol, rng))
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        try:
            data = await asyncio.to_thread(self._fetch, symbol, period, interval)
        except Exception as exc:  # noqa: BLE001 - best effort
            log.warning("History fetch failed (%s)", type(exc).__name__)
            return hit[1] if hit else []
        self._cache[(symbol, rng)] = (time.monotonic(), data)
        return data
