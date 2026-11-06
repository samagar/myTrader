"""Replays setups on history through the same builder, setups and risk plan as live trading.

Stepping every bar through build_context costs hours over a year of minutes. So each session is
scanned once with first_trigger_bar, and only that bar goes through build_context and the real
setup; a test proves this finds the same triggers as stepping every bar. A step is always a real
bar, with `now` at its end, so an unfinished bar is never seen. Bars and volume history come from
one feed, so relative volume compares like with like."""
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from mytrader.config import Settings
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.indicators import NY
from mytrader.engine.risk import RiskPlan, plan_trade
from mytrader.engine.setups import (
    RVOL_MAX_SESSIONS,
    SETUPS,
    base_candidate,
    build_context,
    first_trigger_bar,
    session_volume_curve,
)
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close
from mytrader.providers.yahoo_facts import UNKNOWN

EQUITY = Decimal("100000")  # R multiples don't depend on it; it only has to size a whole share
SLIPPAGE = Decimal("0.0005")  # per side
SWING_SESSIONS = 5
DAILY_WINDOW = 80  # sessions of daily bars a context sees: enough for ATR and the base
INTRADAY_WARMUP = timedelta(days=45)
DAILY_WARMUP = timedelta(days=180)
CHUNK = 10  # symbols in memory at once

Outcome = Literal["target", "stop", "timeout"]


@dataclass(frozen=True)
class TradeResult:
    entered_at: datetime
    exit_at: datetime
    r_multiple: Decimal
    outcome: Outcome


def simulate(side: str, plan: RiskPlan, forward: list[Bar], entered_at: datetime) -> TradeResult | None:
    """Fill at the first forward bar's open, then walk to a stop, a target or the last close.

    A bar touching both counts as a stop. A gap through the stop exits at the open. No forward
    bar, or an open already past the stop, means no trade."""
    if not forward:
        return None
    sign = Decimal(1) if side == "long" else Decimal(-1)
    fill = forward[0].open * (1 + sign * SLIPPAGE)
    risk = (fill - plan.stop) * sign
    if risk <= 0:
        return None
    for bar in forward:
        worst, best = (bar.low, bar.high) if side == "long" else (bar.high, bar.low)
        if (worst - plan.stop) * sign <= 0:
            gapped = (bar.open - plan.stop) * sign < 0
            return _close(sign, fill, risk, bar.open if gapped else plan.stop, bar, entered_at, "stop")
        if (best - plan.target) * sign >= 0:
            return _close(sign, fill, risk, plan.target, bar, entered_at, "target")
    last = forward[-1]
    return _close(sign, fill, risk, last.close, last, entered_at, "timeout")


def _close(sign, fill, risk, price, bar, entered_at, outcome: Outcome) -> TradeResult:
    exit_price = price * (1 - sign * SLIPPAGE)
    return TradeResult(entered_at, bar.ts, (exit_price - fill) * sign / risk, outcome)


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
) -> list[TradeResult]:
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
        scan = build_context(symbol, close, days[day], [], history)
        index = first_trigger_bar(setup, scan)
        if index is None:
            continue
        bar = scan.bars_1m[index]
        now = bar.ts + timedelta(minutes=1)
        past = [b for b in daily if b.ts.astimezone(NY).date() < day][-DAILY_WINDOW:]
        ctx = build_context(symbol, now, scan.bars_1m[: index + 1], past, history)
        trigger = SETUPS[setup](ctx)
        if trigger is None:
            continue
        if on_trigger is not None:
            on_trigger(bar.ts)
        plan = plan_trade(trigger, ctx, EQUITY, UNKNOWN, settings)
        if plan is None:
            continue
        result = simulate(trigger.side, plan, scan.bars_1m[index + 1:], now)
        if result is not None:
            results.append(result)
    return results


def replay_swing(setup: str, symbol: str, daily: list[Bar], settings: Settings) -> list[TradeResult]:
    bars = sorted(daily, key=lambda b: b.ts)
    side = "long" if setup.endswith("long") else "short"
    results: list[TradeResult] = []
    for i in range(len(bars)):
        window = bars[max(0, i + 1 - DAILY_WINDOW): i + 1]
        if not base_candidate(window, side):
            continue
        close = session_close(bars[i].ts.astimezone(NY).date())
        if close is None:
            continue
        ctx = build_context(symbol, close, [], window, {})
        trigger = SETUPS[setup](ctx)
        plan = None if trigger is None else plan_trade(trigger, ctx, EQUITY, UNKNOWN, settings)
        if plan is None:
            continue
        result = simulate(side, plan, bars[i + 1: i + 1 + SWING_SESSIONS], close)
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
