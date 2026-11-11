"""The morning list: stocks worth watching today, from yesterday's daily charts plus overnight
news. It ranks ideas for the user to look at; it is not a signal and has no pass/fail gate."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from decimal import Decimal

from mytrader.engine.news import Headline, NewsFeed, symbol_lean
from mytrader.engine.technicals import BEAR, BULL, Technicals, analyze
from mytrader.engine.universe import UniverseMember
from mytrader.models import Bar
from mytrader.portfolio.calendar import NY

log = logging.getLogger(__name__)

PICKS = 32  # the screen shows 8 and loads more on request
NEWS_CANDIDATES = 40
HISTORY_DAYS = 420  # enough completed sessions for a 200-day average
CACHE_FOR = timedelta(minutes=30)
MIN_ATR_PCT = Decimal("1.8")  # below this a stock rarely gives a day trade worth taking
LEAN = Decimal("0.15")


def completed(bars: list[Bar], now: datetime) -> list[Bar]:
    """Drop today's bar until the session is over, so a half-finished day never reads as a close."""
    local = now.astimezone(NY)
    if local.hour >= 17:
        return bars
    return [b for b in bars if b.ts.astimezone(NY).date() < local.date()]


def indicative_plan(side: str, style: str, t: Technicals) -> dict | None:
    """Rough entry, stop and target from yesterday's chart, so a pick comes with levels. Entry is
    the last close; the stop is a typical move away (1.5 for a swing), pulled in to the 20-day
    support or resistance when that is near; the target is twice the risk. Confirm against the live
    price: these are starting points, not a risk plan."""
    if side == "watch":
        return None
    sign = Decimal(1) if side == "buy" else Decimal(-1)
    atr = t.close * t.atr_pct / 100
    stop = t.close - sign * atr * (Decimal("1.5") if style == "swing" else Decimal(1))
    level = t.support if side == "buy" else t.resistance
    near = level - sign * atr / 10  # just beyond the level
    if (near - stop) * sign > 0 and (t.close - near) * sign >= atr / 2:
        stop = near
    risk = (t.close - stop) * sign
    if risk <= 0:
        return None
    cent = Decimal("0.01")
    return {
        "entry": t.close.quantize(cent), "stop": stop.quantize(cent),
        "target": (t.close + sign * 2 * risk).quantize(cent),
        "risk_pct": (risk / t.close * 100).quantize(Decimal("0.1")), "reward_risk": Decimal(2),
        "hold": "about 2 to 5 sessions" if style == "swing" else "close the same day",
    }


def _entry(t: Technicals, news: list[Headline], shortable: bool | None, source: str) -> dict:
    lean = symbol_lean(news)
    combined = float(t.tilt) * 0.6 + lean * 0.4
    side = "buy" if combined > float(LEAN) else "short" if combined < -float(LEAN) else "watch"
    if side == "short" and shortable is False:
        side = "watch"
    aligned = [r for r in t.readings if r.name in ("50-day average", "20 vs 50-day")]
    trend = len(aligned) == 2 and all(r.stance == (BULL if side == "buy" else BEAR) for r in aligned)
    style = "swing" if side != "watch" and abs(float(t.tilt)) >= 0.5 and trend else "day"
    conviction = int(min(95, 50 + 50 * abs(combined))) if side != "watch" else int(50 * abs(combined) + 25)
    leaning = BULL if side == "buy" else BEAR if side == "short" else None
    why = [r.note for r in t.readings if leaning and r.stance == leaning][:3]
    against = [r.note for r in t.readings if leaning and r.stance not in (leaning, "neutral")][:2]
    tagged = [h for h in news if h.catalyst]
    if tagged:
        why.insert(0, f"{tagged[0].catalyst}: {tagged[0].title}")
        if (lean > 0 and side == "short") or (lean < 0 and side == "buy"):
            against.insert(0, "Overnight news points the other way.")
    return {
        "symbol": t.symbol, "side": side, "style": style, "conviction": conviction,
        "close": t.close, "change_pct": t.change_pct, "atr_pct": t.atr_pct, "two_pct_days": t.two_pct_days,
        "support": t.support, "resistance": t.resistance, "as_of": t.as_of,
        "news_lean": "bullish" if lean > 0 else "bearish" if lean < 0 else "neutral",
        "plan": indicative_plan(side, style, t),
        "why": why, "against": against, "source": source,
        "readings": [{"name": r.name, "value": r.value, "stance": r.stance, "note": r.note} for r in t.readings],
        "news": [{"title": h.title, "source": h.source, "url": h.url, "ts": h.ts, "catalyst": h.catalyst,
                  "lean": h.lean} for h in news[:4]],
    }


class MorningService:
    def __init__(
        self,
        members: Callable[[], list[UniverseMember]],
        daily_get: Callable[..., Awaitable[dict]],
        news: NewsFeed,
        watchlist: Callable[[], list[str]],
        holdings: Callable[[], list[str]],
        clock: Callable[[], datetime],
    ) -> None:
        self._members, self._daily, self._news = members, daily_get, news
        self._watchlist, self._holdings, self._clock = watchlist, holdings, clock
        self._cache: dict | None = None
        self._built: datetime | None = None
        self._task: asyncio.Task | None = None
        self._watch_task: asyncio.Task | None = None

    def invalidate(self) -> None:
        """The watchlist changed: refresh just those names now, not the whole scan."""
        if self._cache is None:
            self._built = None
            return
        self._watch_task = asyncio.create_task(self._refresh_watch())

    async def _refresh_watch(self) -> None:
        try:
            now = self._clock()
            members = {m.symbol: m for m in self._members()}
            watch = self._watchlist()
            bars = await self._daily(watch, "1Day", now - timedelta(days=HISTORY_DAYS), now) if watch else {}
            heads = await self._news.get(watch) if watch else []
            tech = {s: t for s in watch if (t := analyze(s, completed(bars.get(s, []), now)))}
            mine = []
            for s, t in tech.items():
                m = members.get(s)
                mine.append(_entry(t, [h for h in heads if s in h.symbols], m.shortable if m else None, "watchlist"))
            if self._cache is not None:
                self._cache = {**self._cache, "watchlist": mine, "no_data": [s for s in watch if s not in tech]}
        except Exception:
            log.exception("Watchlist refresh failed")

    def view(self) -> dict:
        """What is known now. A rebuild runs in the background, so this never waits."""
        stale = self._built is None or self._clock() - self._built > CACHE_FOR
        if stale and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._build())
        building = self._task is not None and not self._task.done()
        base = self._cache or {"as_of": None, "picks": [], "watchlist": []}
        return {**base, "building": building}

    async def _build(self) -> None:
        try:
            self._cache = await self._compute()
            self._built = self._clock()
        except Exception:
            log.exception("Morning list failed")
            self._built = self._clock()  # try again after the cache interval, not in a loop

    async def _compute(self) -> dict:
        now = self._clock()
        members = {m.symbol: m for m in self._members()}
        watch = self._watchlist()
        held = self._holdings()
        symbols = list(dict.fromkeys([*members, *watch, *held]))
        if not symbols:
            return {"as_of": None, "picks": [], "watchlist": []}
        bars = await self._daily(symbols, "1Day", now - timedelta(days=HISTORY_DAYS), now)
        tech: dict[str, Technicals] = {}
        for sym in symbols:
            t = analyze(sym, completed(bars.get(sym, []), now))
            if t is not None:
                tech[sym] = t
        movable = [s for s, t in tech.items() if s in members and t.atr_pct >= MIN_ATR_PCT and s not in watch]
        movable.sort(key=lambda s: (-abs(float(tech[s].tilt)), s))
        shortlist = movable[:NEWS_CANDIDATES]
        news_symbols = list(dict.fromkeys([*shortlist, *watch, *held]))
        headlines = await self._news.get(news_symbols) if news_symbols else []
        by_symbol: dict[str, list[Headline]] = {}
        for h in headlines:
            for s in h.symbols:
                by_symbol.setdefault(s, []).append(h)

        def entry(sym: str, source: str) -> dict:
            m = members.get(sym)
            return _entry(tech[sym], by_symbol.get(sym, []), m.shortable if m else None, source)

        picks = [entry(s, "scan") for s in shortlist]
        # news tips the balance: a catalyst in the stock's direction moves it up the list
        picks = [p for p in picks if p["side"] != "watch"]
        picks.sort(key=lambda p: (-(p["conviction"] + (8 if p["news"] else 0)), p["symbol"]))
        picks = picks[:PICKS]
        mine = [entry(s, "watchlist") for s in watch if s in tech]
        missing = [s for s in watch if s not in tech]
        return {
            "as_of": max((t.as_of for t in tech.values()), default=None),
            "picks": picks,
            "watchlist": mine,
            "no_data": missing,
            "news_count": len(headlines),
        }

    async def technicals(self, symbol: str) -> Technicals | None:
        now = self._clock()
        feed = symbol.replace("-", ".")  # the bars source spells class shares BRK.B, not BRK-B
        bars = await self._daily([feed], "1Day", now - timedelta(days=HISTORY_DAYS), now)
        return analyze(symbol, completed(bars.get(feed, []), now))

    async def trending(self) -> list[Headline]:
        return await self._news.trending()

    def analysed(self, symbol: str) -> dict | None:
        """The morning-list entry for a stock, if it is on today's list or your watchlist."""
        cache = self._cache or {}
        return next((e for e in [*cache.get("picks", []), *cache.get("watchlist", [])] if e["symbol"] == symbol), None)

    async def symbol_headlines(self, symbol: str) -> list[Headline]:
        return await self._news.get([symbol.replace("-", ".")])

    async def headlines(self, limit: int = 40) -> list[Headline]:
        """Recent news for the stocks being followed: watchlist, holdings, and today's picks."""
        names = list(dict.fromkeys([
            *self._watchlist(), *self._holdings(), *(p["symbol"] for p in (self._cache or {}).get("picks", [])),
        ]))
        return (await self._news.get(names))[:limit] if names else []
