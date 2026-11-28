"""A long-term quality screen: large, established companies and low-cost ETFs ranked on published numbers.

This is a screen with fixed, visible rules, not advice: it says which names score best on profitability,
growth, balance sheet and price sanity today, and shows every number behind the score. Data comes from
Yahoo Finance and is cached for several hours; any symbol that fails to load is left out."""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal

log = logging.getLogger(__name__)

TOP = 5
CACHE_SECONDS = 6 * 3600
PARALLEL = 8

# Large, long-established companies across sectors, and broad low-cost funds.
STOCKS = [
    "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "BRK-B", "JPM", "V", "MA", "UNH", "JNJ", "LLY", "PG", "KO", "PEP",
    "COST", "WMT", "HD", "MCD", "ABBV", "MRK", "AVGO", "ORCL", "ADBE", "CRM", "CSCO", "TXN", "QCOM", "LIN", "ACN", "NKE",
    "HON", "CAT", "DE", "UNP", "GE", "RTX", "LMT", "XOM", "CVX", "NEE", "AMGN", "GILD", "ISRG", "SYK", "MDT", "TMO", "DHR",
    "SPGI", "MCO", "BLK", "AXP", "ICE", "CME", "ADP", "PAYX", "ITW", "ECL", "SHW", "ZTS", "REGN", "VRTX", "INTU", "NOW",
    "MSCI", "FAST", "ROP", "CTAS", "APH", "MMC", "AON", "TJX", "ORLY", "AZO", "LRCX", "KLAC", "ASML", "TSM", "NVO", "NOC",
]
ETFS = [
    "VOO", "VTI", "IVV", "SPLG", "QQQ", "SCHG", "VUG", "VTV", "SCHD", "VIG", "DGRO", "VYM", "VXUS", "VEA", "VWO", "VT",
    "SCHB", "ITOT", "IWF", "MGK", "RSP", "XLK", "XLV", "XLF", "VGT", "VHT", "BND", "SCHX", "SPYG", "IJH",
]


def _fetch(symbol: str) -> dict:
    import yfinance

    return dict(yfinance.Ticker(symbol).info)


def _pace(symbol: str) -> float | None:
    """The stock's own annual price growth over the last three years (compounded), from weekly closes."""
    import yfinance

    closes = [float(c) for c in yfinance.Ticker(symbol).history(period="3y", interval="1wk")["Close"].dropna().tolist()]
    if len(closes) < 100 or closes[0] <= 0:
        return None
    years = (len(closes) - 1) / 52
    return (closes[-1] / closes[0]) ** (1 / years) - 1


def _n(info: dict, key: str) -> float | None:
    v = info.get(key)
    return float(v) if isinstance(v, (int, float)) and v == v else None


def _scale(x: float | None, lo: float, hi: float, points: float) -> float:
    """0 points at `lo`, full points at `hi` (works downhill too when lo > hi), clamped."""
    if x is None:
        return 0.0
    frac = (x - lo) / (hi - lo)
    return max(0.0, min(1.0, frac)) * points


def score_stock(info: dict) -> dict | None:
    margin, roe, rev, earn = _n(info, "profitMargins"), _n(info, "returnOnEquity"), _n(info, "revenueGrowth"), _n(info, "earningsGrowth")
    de, fcf, fpe = _n(info, "debtToEquity"), _n(info, "freeCashflow"), _n(info, "forwardPE")
    price, d200 = _n(info, "currentPrice") or _n(info, "regularMarketPrice"), _n(info, "twoHundredDayAverage")
    beta = _n(info, "beta")
    if price is None or margin is None:
        return None
    pts = {
        "Profit margin": _scale(margin, 0.05, 0.20, 20),
        "Return on equity": _scale(roe, 0.08, 0.25, 15),
        "Revenue growth": _scale(rev, 0.0, 0.12, 10),
        "Earnings growth": _scale(earn, 0.0, 0.15, 5),
        "Debt": _scale(de, 200, 50, 15) if de is not None and de >= 0 else 0.0,
        "Free cash flow": 10.0 if fcf and fcf > 0 else 0.0,
        "Valuation": _scale(fpe, 40, 20, 15) if fpe and fpe > 0 else 0.0,
        "Steadiness": _scale(beta, 1.6, 1.0, 10),  # a beta near 1 or below moves with the market or less
    }
    facts = []
    facts.append(f"Profit margin {margin * 100:.0f}%")
    if roe is not None:
        facts.append(f"Return on equity {roe * 100:.0f}%")
    if rev is not None:
        facts.append(f"Revenue growth {rev * 100:+.0f}%")
    if earn is not None:
        facts.append(f"Earnings growth {earn * 100:+.0f}%")
    if de is not None and de >= 0:
        facts.append(f"Debt to equity {de / 100:.2f}")
    if fpe and fpe > 0:
        facts.append(f"Forward P/E {fpe:.1f}")
    if beta is not None:
        facts.append(f"Beta {beta:.2f}")
    flags = []
    if price and d200 and price < d200:
        flags.append("Trading below its 200-day average")
    if beta is not None and beta > 1.5:
        flags.append("Swings much more than the market (beta above 1.5)")
    if fpe and fpe > 35:
        flags.append("Priced for growth (forward P/E above 35)")
    if de is not None and de > 150:
        flags.append("Carries a lot of debt")
    if not (fcf and fcf > 0):
        flags.append("Free cash flow is not positive")
    return _row(info, price, round(sum(pts.values())), facts, flags)


def score_etf(info: dict) -> dict | None:
    fee = _n(info, "netExpenseRatio")
    assets, five = _n(info, "totalAssets"), _n(info, "fiveYearAverageReturn")
    pe, price, d200 = _n(info, "trailingPE"), _n(info, "regularMarketPrice") or _n(info, "currentPrice"), _n(info, "twoHundredDayAverage")
    if price is None or fee is None:
        return None
    pts = {
        "Cost": _scale(fee, 0.40, 0.05, 30),
        "Size": _scale(assets, 1e9, 50e9, 20),
        "Five-year return": _scale(five, 0.05, 0.15, 30),
        "Valuation": _scale(pe, 30, 20, 10) if pe and pe > 0 else 0.0,
        "Trend": 10.0 if d200 and price >= d200 else 0.0,
    }
    facts = [f"Fee {fee:.2f}% a year"]
    if assets:
        facts.append(f"Assets ${assets / 1e9:.0f}B")
    if five is not None:
        facts.append(f"5-year average return {five * 100:.1f}%")
    if _n(info, "yield"):
        facts.append(f"Yield {info['yield'] * 100:.1f}%")
    flags = []
    if price and d200 and price < d200:
        flags.append("Trading below its 200-day average")
    if pe and pe > 28:
        flags.append("Holdings are richly valued (P/E above 28)")
    if assets is not None and assets < 5e9:
        flags.append("Small fund")
    return _row(info, price, round(sum(pts.values())), facts, flags, etf=True)


def _d(x: float | None) -> Decimal | None:
    return None if x is None else Decimal(str(round(x, 2)))


ANALYST_MONTHS = 12  # analysts' price targets are 12-month targets


def months_to_target(target: float | None, price: float, pace: float | None) -> int | None:
    """Months for the price to reach the target if it grew at `pace` a year (compounded). None when it cannot be worked out."""
    if not target or target <= price or pace is None or pace <= 0:
        return None
    return max(1, min(120, round(12 * math.log(target / price) / math.log(1 + pace))))


def time_fields(target: float | None, price: float, pace: float | None, pace_label: str, analysts: bool) -> dict:
    """How long the target might take: the analysts' own horizon for a company, and the pace the stock or fund has actually run at."""
    return {
        "analyst_months": ANALYST_MONTHS if analysts and target else None,
        "pace_months": months_to_target(target, price, pace), "pace_label": pace_label,
        "pace_pct": None if pace is None else _d(pace * 100),
    }


def plan_for(info: dict, price: float, etf: bool, pace: float | None = None) -> dict:
    """Where to consider buying, a target, and the level at which to re-check the reason for owning it.

    Entry comes from the trend: a stock below its 200-day average waits to climb back above it; one far above its
    50-day average waits for a pullback; otherwise buying in the zone between a little under the 50-day average
    and today's price is reasonable, ideally in two or three steps. The target is the analysts' average for a
    company, and for a fund what its own five-year average return would add in a year (a reference, not a forecast).
    The review level is 10% under the 200-day average."""
    d50, d200 = _n(info, "fiftyDayAverage"), _n(info, "twoHundredDayAverage")
    if d200 and price < d200:
        status, text = "wait_trend", f"Below its 200-day average (${d200:.2f}). Wait for it to climb back above that."
        low, high = d200, d200 * 1.03
    elif d50 and price > d50 * 1.08:
        status, text = "wait_pullback", f"Well above its 50-day average (${d50:.2f}). Wait for a pullback toward it."
        low, high = d50 * 0.98, d50 * 1.02
    else:
        status, text = "buy_zone", "Near its recent average: a reasonable zone to build a position, in two or three steps."
        low, high = min(price, d50 or price) * 0.98, price
    target, note = None, ""
    if etf:
        five = _n(info, "fiveYearAverageReturn")
        if five is not None and five > 0:
            target, note = price * (1 + min(five, 0.15)), f"A year of its own {five * 100:.1f}% five-year average return. A reference, not a forecast."
    else:
        mean, lo, hi, n = _n(info, "targetMeanPrice"), _n(info, "targetLowPrice"), _n(info, "targetHighPrice"), _n(info, "numberOfAnalystOpinions")
        if mean and mean > price:
            target = mean
            note = f"Average of {int(n)} analysts" if n else "Analyst average"
            if lo and hi:
                note += f" (range ${lo:.2f} to ${hi:.2f})"
        elif mean:
            note = "Already at or above the analysts' average target."
    review = d200 * 0.9 if d200 else price * 0.85
    ref = high
    if etf:
        five = _n(info, "fiveYearAverageReturn")
        pace, label = (min(five, 0.15) if five else None), "5-year"
    else:
        label = "3-year"  # the caller fills in the stock's own 3-year pace once it is known
    return {
        "status": status, "status_text": text, "entry_low": _d(low), "entry_high": _d(high), "target": _d(target), "target_note": note,
        "upside_pct": _d((target / ref - 1) * 100) if target else None, "review_below": _d(review),
        "downside_pct": _d((1 - review / ref) * 100),
        "time": time_fields(target, price, pace, label, analysts=not etf),
    }


def _row(info: dict, price: float, score: int, facts: list[str], flags: list[str], etf: bool = False) -> dict:
    return {"name": info.get("longName") or info.get("shortName") or "", "sector": info.get("sector") or info.get("category") or "",
            "group": info.get("sector") or info.get("category") or info.get("longName") or "",
            "plan": plan_for(info, price, etf),
            "price": Decimal(str(round(price, 2))), "score": score, "facts": facts, "flags": flags}


PER_GROUP = 2  # at most this many from one sector (or fund category), so the five are not one bet


def _rank(rows: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen: dict[str, int] = {}
    for r in sorted(rows, key=lambda r: (-r["score"], r["symbol"])):
        if seen.get(r["group"], 0) >= PER_GROUP:
            continue
        seen[r["group"]] = seen.get(r["group"], 0) + 1
        out.append(r)
        if len(out) == TOP:
            break
    return out


class LongTermScreen:
    def __init__(self, fetch: Callable[[str], dict] = _fetch, clock: Callable[[], datetime] | None = None,
                 history: Callable[[str], float | None] | None = None) -> None:
        self._fetch = fetch
        self._history = history or _pace
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._cache: tuple[float, dict] | None = None
        self._lock = asyncio.Lock()

    async def view(self) -> dict:
        async with self._lock:
            if self._cache and time.monotonic() - self._cache[0] < CACHE_SECONDS:
                return self._cache[1]
            result = await self._build()
            if result["stocks"] or result["etfs"]:  # do not keep an empty result from an outage
                self._cache = (time.monotonic(), result)
            return result

    async def _build(self) -> dict:
        gate = asyncio.Semaphore(PARALLEL)

        async def one(symbol: str, scorer) -> dict | None:
            async with gate:
                try:
                    info = await asyncio.to_thread(self._fetch, symbol)
                except Exception as exc:  # noqa: BLE001 - one symbol must not sink the list
                    log.warning("Long-term fetch failed for %s (%s)", symbol, type(exc).__name__)
                    return None
            row = scorer(info)
            return {"symbol": symbol, **row} if row else None

        stocks = [r for r in await asyncio.gather(*(one(s, score_stock) for s in STOCKS)) if r]
        etfs = [r for r in await asyncio.gather(*(one(s, score_etf) for s in ETFS)) if r]
        top_stocks = _rank(stocks)
        for row in top_stocks:  # only the five shown need price history for the pace
            try:
                pace = await asyncio.to_thread(self._history, row["symbol"])
            except Exception as exc:  # noqa: BLE001 - the pace is a nice-to-have
                log.warning("Pace unavailable for %s (%s)", row["symbol"], type(exc).__name__)
                pace = None
            plan = row["plan"]
            if plan["target"] is not None:
                plan["time"] = time_fields(float(plan["target"]), float(row["price"]), pace, "3-year", analysts=True)
        return {
            "as_of": self._clock(), "stocks": top_stocks, "etfs": _rank(etfs), "screened": len(stocks) + len(etfs),
            "note": "A screen on published numbers with fixed rules. It is not investment advice: check each name yourself before buying.",
        }
