"""Ticker lookup through Yahoo Finance: suggestions as you type, and basic facts for one stock.
Best effort: a failure gives an empty answer, never an exception."""
import asyncio
import logging
import re
import time
from decimal import Decimal

log = logging.getLogger(__name__)
SYMBOL = re.compile(r"^[A-Z0-9.\-^=]{1,12}$")


INFO_TTL = 600  # seconds a ticker's facts stay fresh
SEARCH_TTL = 3600
_cache: dict[tuple, tuple[float, object]] = {}


def _cached(key: tuple, ttl: float):
    hit = _cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < ttl else None


def _remember(key: tuple, value):
    """Only good answers are kept, so a failed lookup is retried next time, not served again."""
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = (time.monotonic(), value)


def _search(q: str) -> list[dict]:
    import yfinance

    quotes = yfinance.Search(q, max_results=8, news_count=0).quotes
    return [
        {"symbol": x["symbol"], "name": x.get("shortname") or x.get("longname") or "",
         "type": x.get("quoteType", ""), "exchange": x.get("exchDisp", "")}
        for x in quotes
        if x.get("symbol") and x.get("quoteType") in ("EQUITY", "ETF")
    ]


def _info(symbol: str) -> dict | None:
    import yfinance

    i = yfinance.Ticker(symbol).info
    price = i.get("currentPrice") or i.get("regularMarketPrice")
    if price is None:
        return None
    summary = i.get("longBusinessSummary") or ""
    out = {
        "symbol": symbol, "name": i.get("longName") or i.get("shortName") or symbol,
        "price": price, "change_pct": i.get("regularMarketChangePercent"),
        "previous_close": i.get("previousClose"), "market_cap": i.get("marketCap"),
        "pe": i.get("trailingPE"), "beta": i.get("beta"), "avg_volume": i.get("averageVolume"),
        "high_52w": i.get("fiftyTwoWeekHigh"), "low_52w": i.get("fiftyTwoWeekLow"),
        "dividend_yield": i.get("dividendYield"), "sector": i.get("sector"),
        "industry": i.get("industry"), "type": i.get("quoteType"),
        "summary": (summary[:360] + "…") if len(summary) > 360 else summary,
    }
    # JSON replies carry decimals as strings, never floats
    return {k: Decimal(str(round(v, 4))) if isinstance(v, float) else v for k, v in out.items()}


async def search(q: str) -> list[dict]:
    q = q.strip()
    if not q or len(q) > 30:
        return []
    if (hit := _cached(("s", q.lower()), SEARCH_TTL)) is not None:
        return hit
    try:
        found = await asyncio.to_thread(_search, q)
        if found:
            _remember(("s", q.lower()), found)
        return found
    except Exception as exc:  # noqa: BLE001
        log.warning("Ticker search unavailable: %s", type(exc).__name__)
        return []


async def info(symbol: str) -> dict | None:
    symbol = symbol.strip().upper()
    if not SYMBOL.match(symbol):
        return None
    if (hit := _cached(("i", symbol), INFO_TTL)) is not None:
        return hit
    try:
        facts = await asyncio.to_thread(_info, symbol)
        if facts is not None:
            _remember(("i", symbol), facts)
        return facts
    except Exception as exc:  # noqa: BLE001
        log.warning("Ticker info unavailable: %s", type(exc).__name__)
        return None
