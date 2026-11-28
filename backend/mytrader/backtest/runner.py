"""Replays setups on history through the same builder, setups and risk plan as live trading.

Stepping every bar through build_context costs hours over a year of minutes. So each session is
scanned once with first_trigger_bar, and only that bar goes through build_context and the real
setup; a test proves this finds the same triggers as stepping every bar. A step is always a real
bar, with `now` at its end, so an unfinished bar is never seen. Bars and volume history come from
one feed, so relative volume compares like with like."""
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from mytrader.config import Settings
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.indicators import NY
from mytrader.engine.regime import Regime
from mytrader.engine.risk import RiskPlan, plan_trade
from mytrader.engine.score import score
from mytrader.engine.technicals import analyze
from mytrader.engine.signals import _r_multiple, step
from mytrader.engine.setups import (
    RVOL_MAX_SESSIONS,
    SETUPS,
    base_candidate,
    build_context,
    first_trigger_bar,
    session_volume_curve,
)
from mytrader.engine.universe import HISTORY_SESSIONS, MIN_AVG_DOLLAR_VOLUME, MIN_PRICE
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close
from mytrader.providers.yahoo_facts import UNKNOWN

EQUITY = Decimal("100000")  # R multiples don't depend on it; it only has to size a whole share
SWING_SESSIONS = 5
DAILY_WINDOW = 80  # sessions of daily bars a context sees: enough for ATR and the base
INTRADAY_WARMUP = timedelta(days=45)
DAILY_WARMUP = timedelta(days=180)
CHUNK = 10  # symbols in memory at once
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)

Outcome = Literal["target", "stop", "timeout"]
Market = Callable[[datetime], tuple[Regime | None, Decimal | None]]  # the regime and SPY change then


@dataclass(frozen=True)
class TradeResult:
    entered_at: datetime
    exit_at: datetime
    r_multiple: Decimal
    outcome: Outcome
    score: int | None = None  # set when the replay is given a market
    gap_pct: Decimal | None = None  # size of the opening gap, either way
    tilt: Decimal | None = None  # daily-chart tilt at entry, -1 (bearish) to +1 (bullish)
    ma50: str | None = None  # stance of price against the 50-day average
    rsi: str | None = None  # RSI(14) at entry


@dataclass
class _Trade:
    """The fields the shared lifecycle reads, without a database row."""

    side: str
    entry_low: Decimal
    entry_high: Decimal
    stop: Decimal
    target: Decimal
    valid_until: datetime
    invalidate_price: Decimal
    created_at: datetime
    state: str = "open"
    touched_at: datetime | None = None
    last_price: Decimal | None = None
    resolved_at: datetime | None = None
    exit_price: Decimal | None = None
    r_multiple: Decimal | None = None


def simulate(
    side: str, plan: RiskPlan, forward: list[Bar], created_at: datetime, bar_length: timedelta = MINUTE
) -> TradeResult | None:
    """Walk bars through the same lifecycle as a live signal. A trade happens only if price
    touches the entry zone in time; it then runs to a stop, a target or the last close."""
    trade = _Trade(side, plan.entry_low, plan.entry_high, plan.stop, plan.target, plan.valid_until,
                   plan.invalidate_price, created_at)
    for bar in forward:
        step(trade, bar.open, bar.high, bar.low, bar.close, bar.ts, bar.ts + bar_length)
        if trade.state != "open":
            break
    if trade.touched_at is None:
        return None
    if trade.state == "open":
        last = forward[-1]
        return TradeResult(trade.touched_at, last.ts, _r_multiple(trade, last.close), "timeout")
    return TradeResult(trade.touched_at, trade.resolved_at, trade.r_multiple, trade.state)


def _liquid(past: list[Bar]) -> bool:
    """The universe filter as of that day, from bars that existed then, so a name that only
    became liquid later doesn't lend the test its past."""
    recent = past[-HISTORY_SESSIONS:]
    if len(recent) < HISTORY_SESSIONS or recent[-1].close <= MIN_PRICE:
        return False
    return sum((b.close * b.volume for b in recent), Decimal(0)) / HISTORY_SESSIONS >= MIN_AVG_DOLLAR_VOLUME


def _gap_pct(session: list[Bar], past: list[Bar]) -> Decimal | None:
    return abs(session[0].open / past[-1].close - 1) * 100 if past and past[-1].close else None


def _scored(result: TradeResult | None, trigger, plan: RiskPlan, ctx, market: Market | None) -> TradeResult | None:
    """Scores a trade as the live scan would, facts unknown. None drops it, as live does."""
    if result is None or market is None:
        return result
    regime, spy = market(ctx.now)
    scored = score(trigger, plan, ctx, regime, UNKNOWN, spy)
    return None if scored is None else replace(result, score=scored.score)


def _sessions(bars: list[Bar]) -> dict:
    days: dict = {}
    for bar in sorted(bars, key=lambda b: b.ts):
        days.setdefault(bar.ts.astimezone(NY).date(), []).append(bar)
    return days


def replay_intraday(
    setup: str,
    symbol: str,
    bars_1m: list[Bar],
    daily: list[Bar],
    settings: Settings,
    on_trigger: Callable[[datetime], None] | None = None,
    market: Market | None = None,
    min_gap_pct: Decimal | None = None,
) -> list[TradeResult]:
    """With min_gap_pct, only sessions that opened with a gap that size, as the in-play list does."""
    days = _sessions(bars_1m)
    order = sorted(days)
    daily = sorted(daily, key=lambda b: b.ts)
    results: list[TradeResult] = []
    curves: dict = {}
    for n, day in enumerate(order):
        close = session_close(day)
        if close is None:
            continue
        history = {d: curves[d] for d in order[max(0, n - RVOL_MAX_SESSIONS):n]}
        curves[day] = session_volume_curve(days[day])
        past = [b for b in daily if b.ts.astimezone(NY).date() < day][-DAILY_WINDOW:]
        if not _liquid(past):
            continue
        gap = _gap_pct(days[day], past)
        if min_gap_pct is not None and (gap is None or gap < min_gap_pct):
            continue
        scan = build_context(symbol, close, days[day], [], history)
        index = first_trigger_bar(setup, scan)
        if index is None:
            continue
        bar = scan.bars_1m[index]
        now = bar.ts + timedelta(minutes=1)
        ctx = build_context(symbol, now, scan.bars_1m[: index + 1], past, history)
        trigger = SETUPS[setup](ctx)
        if trigger is None:
            continue
        if on_trigger is not None:
            on_trigger(bar.ts)
        plan = plan_trade(trigger, ctx, EQUITY, UNKNOWN, settings)
        if plan is None:
            continue
        result = _scored(simulate(trigger.side, plan, scan.bars_1m[index + 1:], now), trigger, plan, ctx, market)
        if result is not None:
            tech = analyze(symbol, past)
            extra = {}
            if tech is not None:
                by = {r.name: r for r in tech.readings}
                extra = {"tilt": tech.tilt, "ma50": by["50-day average"].stance if "50-day average" in by else None,
                         "rsi": by["RSI (14)"].value if "RSI (14)" in by else None}
            results.append(replace(result, gap_pct=gap, **extra))
    return results


def replay_swing(
    setup: str, symbol: str, daily: list[Bar], settings: Settings, market: Market | None = None
) -> list[TradeResult]:
    bars = sorted(daily, key=lambda b: b.ts)
    side = "long" if setup.endswith("long") else "short"
    results: list[TradeResult] = []
    for i in range(len(bars)):
        window = bars[max(0, i + 1 - DAILY_WINDOW): i + 1]
        if not base_candidate(window, side) or not _liquid(window[:-1]):
            continue
        close = session_close(bars[i].ts.astimezone(NY).date())
        if close is None:
            continue
        ctx = build_context(symbol, close, [], window, {})
        trigger = SETUPS[setup](ctx)
        plan = None if trigger is None else plan_trade(trigger, ctx, EQUITY, UNKNOWN, settings)
        if plan is None:
            continue
        result = _scored(simulate(side, plan, bars[i + 1: i + 1 + SWING_SESSIONS], close, DAY), trigger, plan, ctx, market)
        if result is not None:
            results.append(result)
    return results


async def run_backtest(
    setup: str,
    symbols: list[str],
    start: datetime,
    end: datetime,
    cache: BarCache,
    settings: Settings,
) -> list[TradeResult]:
    swing = setup.startswith("base")
    results: list[TradeResult] = []
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i: i + CHUNK]
        daily = await cache.get(chunk, "1Day", start - DAILY_WARMUP, end)
        minutes = {} if swing else await cache.get(chunk, "1Min", start - INTRADAY_WARMUP, end)
        for symbol in chunk:
            if swing:
                found = replay_swing(setup, symbol, daily.get(symbol, []), settings)
            else:
                found = replay_intraday(setup, symbol, minutes.get(symbol, []), daily.get(symbol, []), settings)
            results += [r for r in found if r.entered_at >= start]
    return sorted(results, key=lambda r: r.entered_at)
