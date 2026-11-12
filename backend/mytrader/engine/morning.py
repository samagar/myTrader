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
DAY_MIN_ATR = Decimal("2.5")  # a day trade needs room: the typical daily move must be at least this
DAY_MIN_SCORE = 45
DAY_CANDIDATES = 25  # day-trade names sent for a news check
BOUNCE_CANDIDATES = 12
MIN_DOLLAR_VOLUME = Decimal(20_000_000)  # a day or bounce trade needs a stock others trade in size
BOUNCE_RSI = Decimal(35)
# the order the list is dealt in, so the top of the screen mixes swing, day and bounce ideas
MIX = ("swing", "day", "swing", "bounce", "day", "swing", "day", "swing")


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


def is_bounce_short(t: Technicals) -> bool:
    """A long downtrend that is oversold right now: below its 50 and 200-day averages, short-term
    average under the medium one, RSI low. Shorting here is the late move; the setup waits for a bounce."""
    stances = {r.name: r.stance for r in t.readings}
    return (
        stances.get("50-day average") == BEAR and stances.get("20 vs 50-day") == BEAR
        and stances.get("200-day average", BEAR) == BEAR and t.rsi is not None and t.rsi <= BOUNCE_RSI
    )


def bounce_plan(t: Technicals) -> dict | None:
    """Sell the bounce, not the low: enter about one typical day above the close, stop 1.5 days
    above that, target twice the risk."""
    atr = t.close * t.atr_pct / 100
    entry = t.close + atr
    stop = entry + atr * Decimal("1.5")
    risk = stop - entry
    if risk <= 0:
        return None
    cent = Decimal("0.01")
    return {
        "entry": entry.quantize(cent), "stop": stop.quantize(cent), "target": (entry - 2 * risk).quantize(cent),
        "risk_pct": (risk / entry * 100).quantize(Decimal("0.1")), "reward_risk": Decimal(2),
        "hold": "about 2 to 5 sessions",
    }


def day_score(t: Technicals, news: list[Headline], gap: Decimal | None) -> int:
    """0 to 100: how much room and attention a stock has for an in-and-out trade. Typical daily
    move, busy volume, a gap or a big last session, and a news catalyst all add."""
    move = abs(float(gap)) if gap is not None else abs(float(t.change_pct))
    score = (
        35 * min(float(t.atr_pct) / 6, 1) + 25 * min(float(t.rel_volume) / 3, 1)
        + 20 * min(move / 4, 1) + (20 if any(h.catalyst for h in news) else 0)
    )
    return int(round(score))


def day_entry(t: Technicals, news: list[Headline], shortable: bool | None, gap: Decimal | None) -> dict | None:
    """A day-trade idea, or None when the stock has no room, no attention, or no clear direction.
    Direction follows the gap (else the last session's move) and the overnight news."""
    if t.atr_pct < DAY_MIN_ATR:
        return None
    score = day_score(t, news, gap)
    if score < DAY_MIN_SCORE:
        return None
    lean = symbol_lean(news)
    push = float(gap) / 3 if gap is not None else float(t.change_pct) / 4
    combined = max(-1.0, min(1.0, push)) * 0.6 + lean * 0.4
    side = "buy" if combined > float(LEAN) else "short" if combined < -float(LEAN) else None
    if side is None or (side == "short" and shortable is False):
        return None
    e = _entry(t, news, shortable, "scan")
    sign = Decimal(1) if side == "buy" else Decimal(-1)
    why = []
    if gap is not None and abs(gap) >= 1:
        why.append(f"{'Up' if gap > 0 else 'Down'} {abs(gap):.1f}% before the open: the gap is the day's first move.")
    elif abs(t.change_pct) >= 1.5:
        why.append(f"Moved {t.change_pct:+.1f}% last session, so it is in play.")
    if t.rel_volume >= Decimal("1.3"):
        why.append(f"Trading {t.rel_volume:.1f}x its normal volume.")
    why.append(f"Typical move {t.atr_pct}% a day: enough room for a 2% target.")
    tagged = [h for h in news if h.catalyst]
    if tagged:
        why.insert(0, f"{tagged[0].catalyst}: {tagged[0].title}")
    against = [] if (lean * float(sign)) >= 0 else ["Overnight news points the other way."]
    return {**e, "side": side, "style": "day", "setup": "day", "conviction": min(95, score + 20), "day_score": score,
            "gap_pct": gap, "plan": indicative_plan(side, "day", t), "why": why[:4], "against": against}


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
    plan, setup = indicative_plan(side, style, t), "trend"
    if shortable is not False and lean <= 0.3 and is_bounce_short(t):
        plan = bounce_plan(t)
        if plan:
            side, style, setup, leaning = "short", "swing", "bounce_short", BEAR
            conviction = int(min(90, 50 + 50 * abs(float(t.tilt))))
            why = [r.note for r in t.readings if r.stance == BEAR][:3]
            why.insert(0, f"Oversold (RSI {t.rsi:.0f}) in a long downtrend. Wait for a bounce to about ${plan['entry']}, then short.")
            against = [r.note for r in t.readings if r.name.startswith("RSI")][:1]
    return {
        "symbol": t.symbol, "side": side, "style": style, "setup": setup, "conviction": conviction,
        "close": t.close, "change_pct": t.change_pct, "atr_pct": t.atr_pct, "two_pct_days": t.two_pct_days,
        "support": t.support, "resistance": t.resistance, "as_of": t.as_of,
        "news_lean": "bullish" if lean > 0 else "bearish" if lean < 0 else "neutral",
        "plan": plan,
        "why": why, "against": against, "source": source,
        "readings": [{"name": r.name, "value": r.value, "stance": r.stance, "note": r.note} for r in t.readings],
        "news": [{"title": h.title, "source": h.source, "url": h.url, "ts": h.ts, "catalyst": h.catalyst,
                  "lean": h.lean} for h in news[:4]],
    }


def deal(kinds: dict[str, list[dict]]) -> list[dict]:
    """Deal the ranked ideas out in MIX order (swing, day, swing, bounce ...), so the top of the list
    is not all one kind. A kind that runs out is skipped; leftovers follow in their own order."""
    queues = {k: list(v) for k, v in kinds.items()}
    out: list[dict] = []
    seen: set[str] = set()
    while any(queues.values()):
        for kind in MIX:
            q = queues.get(kind)
            while q:
                p = q.pop(0)
                if p["symbol"] not in seen:
                    seen.add(p["symbol"])
                    out.append(p)
                    break
    return out


class MorningService:
    def __init__(
        self,
        members: Callable[[], list[UniverseMember]],
        daily_get: Callable[..., Awaitable[dict]],
        news: NewsFeed,
        watchlist: Callable[[], list[str]],
        holdings: Callable[[], list[str]],
        clock: Callable[[], datetime],
        quotes: Callable[[list[str]], Awaitable[dict]] | None = None,
    ) -> None:
        self._quotes = quotes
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
        eligible = [s for s, t in tech.items() if s in members and s not in watch]
        liquid = [s for s in eligible if tech[s].dollar_volume >= MIN_DOLLAR_VOLUME]
        movable = [s for s in eligible if tech[s].atr_pct >= MIN_ATR_PCT]
        movable.sort(key=lambda s: (-abs(float(tech[s].tilt)), s))
        # three ways onto the list: a strong trend, a stock with day-trade room and attention, and an
        # oversold downtrend waiting for a bounce. Each gets its own candidates so none crowds out the others.
        by_day = sorted((s for s in liquid if tech[s].atr_pct >= DAY_MIN_ATR),
                        key=lambda s: (-day_score(tech[s], [], None), s))[:DAY_CANDIDATES]
        bounce = sorted((s for s in liquid if is_bounce_short(tech[s]) and tech[s].atr_pct >= DAY_MIN_ATR),
                        key=lambda s: (-float(tech[s].dollar_volume), s))[:BOUNCE_CANDIDATES]
        shortlist = list(dict.fromkeys([*movable[:NEWS_CANDIDATES], *by_day, *bounce]))
        news_symbols = list(dict.fromkeys([*shortlist, *watch, *held]))
        headlines = await self._news.get(news_symbols) if news_symbols else []
        by_symbol: dict[str, list[Headline]] = {}
        for h in headlines:
            for s in h.symbols:
                by_symbol.setdefault(s, []).append(h)
        gaps = await self._gaps({s: tech[s].close for s in shortlist}, now)

        def entry(sym: str, source: str) -> dict:
            m = members.get(sym)
            return _entry(tech[sym], by_symbol.get(sym, []), m.shortable if m else None, source)

        def day(sym: str) -> dict | None:
            m = members.get(sym)
            return day_entry(tech[sym], by_symbol.get(sym, []), m.shortable if m else None, gaps.get(sym))

        def rank(p: dict) -> tuple:
            return (-(p["conviction"] + (8 if p["news"] else 0)), p["symbol"])

        scanned = [entry(s, "scan") for s in movable[:NEWS_CANDIDATES] + bounce if s in shortlist]
        scanned = list({p["symbol"]: p for p in scanned}.values())
        trend = sorted((p for p in scanned if p["side"] != "watch" and p["setup"] == "trend"), key=rank)
        bounced = sorted((p for p in scanned if p["setup"] == "bounce_short"), key=rank)
        days = sorted((d for s in shortlist if (d := day(s)) is not None), key=rank)
        picks = deal({"swing": trend, "day": days, "bounce": bounced})[:PICKS]
        mine = [entry(s, "watchlist") for s in watch if s in tech]
        missing = [s for s in watch if s not in tech]
        return {
            "as_of": max((t.as_of for t in tech.values()), default=None),
            "picks": picks,
            "watchlist": mine,
            "no_data": missing,
            "news_count": len(headlines),
        }

    async def _gaps(self, closes: dict, now: datetime) -> dict[str, Decimal]:
        """How far each stock trades from its last close, only while the day is under way (pre-market
        from 4:00 or regular hours). After the close or on a weekend a quote adds nothing new."""
        local = now.astimezone(NY)
        if self._quotes is None or local.weekday() >= 5 or not 4 <= local.hour < 16:
            return {}
        try:
            quotes = await self._quotes(list(closes))
        except Exception:
            log.exception("Quotes for gaps failed")
            return {}
        return {s: (q.price / closes[s] - 1) * 100 for s, q in quotes.items() if s in closes and closes[s]}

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
