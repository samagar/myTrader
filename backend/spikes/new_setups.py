"""Three new entry ideas, replayed on history through the same risk plan and lifecycle as live
trading. Saves nothing to the app, so the gate is untouched.

    .venv/bin/python -m spikes.new_setups swing      # pullback_50_long, squeeze_long (from 2016)
    .venv/bin/python -m spikes.new_setups intraday   # gap_hold_long (last 365 days)

Judged on the earlier period only (swing before 2024, intraday before 1 July 2026), then the rest
is looked at once. A rule has to clear the live gate in both."""
import asyncio
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

import numpy as np
import pandas as pd

from mytrader.backtest.__main__ import INTRADAY_SYMBOLS, pick_symbols, results_database, window
from mytrader.backtest.runner import (
    CHUNK, DAILY_WARMUP, DAILY_WINDOW, DAY, EQUITY, INTRADAY_WARMUP, SWING_SESSIONS,
    _liquid, replay_intraday, simulate,
)
from mytrader.config import REPO_ROOT, load_settings
from mytrader.db import make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.indicators import NY, opening_range
from mytrader.engine.risk import plan_trade
from mytrader.engine.scanner import GAP_PCT
from mytrader.engine.setups import SETUPS, Trigger, build_context, orb_long
from mytrader.engine.universe import Universe
from mytrader.portfolio.calendar import session_close
from mytrader.providers.alpaca import AlpacaProvider
from mytrader.providers.yahoo_facts import UNKNOWN

SWING_SPLIT = datetime(2024, 1, 1, tzinfo=timezone.utc)
INTRADAY_SPLIT = datetime(2026, 7, 1, tzinfo=timezone.utc)


def _candidates(bars) -> dict[str, np.ndarray]:
    """For each swing idea, the days (as booleans) whose completed bar satisfies the rule."""
    df = pd.DataFrame({k: [float(getattr(b, k)) for b in bars] for k in ("open", "high", "low", "close", "volume")})
    c, h, l, v = df.close, df.high, df.low, df.volume
    sma50, sma20 = c.rolling(50).mean(), c.rolling(20).mean()
    pull = (
        (c > sma50) & (sma50 > sma50.shift(10))  # an uptrend
        & (l.rolling(3).min() <= sma50 * 1.01)  # touched the 50-day, or came within 1%
        & (c > df.open) & (c > c.shift(1)) & (v > v.shift(1))  # and turned up on more volume
    )
    pull &= ~pull.shift(1, fill_value=False)  # the first day only
    width = 4 * c.rolling(20).std() / sma20
    squeezed = width.rolling(5).min().shift(1) <= width.rolling(60).min().shift(1)  # a 60-day low
    squeeze = (
        squeezed & (c > h.rolling(20).max().shift(1)) & (v >= 1.5 * v.rolling(20).mean().shift(1)) & (c > sma50)
    )
    squeeze &= ~squeeze.shift(1, fill_value=False)
    return {"pullback_50_long": pull.fillna(False).to_numpy(), "squeeze_long": squeeze.fillna(False).to_numpy()}


def _stop_ref(setup: str, window_bars, bar) -> Decimal:
    if setup == "pullback_50_long":
        return min(b.low for b in window_bars[-3:])  # under the pullback
    return sum((b.close for b in window_bars[-20:]), Decimal(0)) / 20  # the middle band


def replay_swing_idea(symbol: str, daily, settings) -> dict[str, list]:
    bars = sorted(daily, key=lambda b: b.ts)
    out: dict[str, list] = defaultdict(list)
    if len(bars) < 130:
        return out
    for setup, hits in _candidates(bars).items():
        for i in np.flatnonzero(hits):
            if i < 120:
                continue
            win = bars[max(0, i + 1 - DAILY_WINDOW): i + 1]
            if not _liquid(win[:-1]):
                continue
            close = session_close(bars[i].ts.astimezone(NY).date())
            if close is None:
                continue
            level = bars[i].high if setup == "pullback_50_long" else bars[i].close
            trigger = Trigger(setup, "swing", "long", level, _stop_ref(setup, win, bars[i]), [])
            ctx = build_context(symbol, close, [], win, {})
            plan = plan_trade(trigger, ctx, EQUITY, UNKNOWN, settings)
            if plan is None:
                continue
            result = simulate("long", plan, bars[i + 1: i + 1 + SWING_SESSIONS], close, DAY)
            if result is not None:
                out[setup].append(result)
    return out


def gap_hold_long(ctx):
    """orb_long on a gap up of 3%+ whose opening 15 minutes never gave back half the gap."""
    trigger = orb_long(ctx)
    rng = opening_range(ctx.bars_1m, 15)
    if trigger is None or rng is None or ctx.prior is None:
        return None
    gap_open = ctx.bars_1m[0].open
    if gap_open < ctx.prior.close * Decimal("1.03"):
        return None
    if rng[1] <= ctx.prior.close + (gap_open - ctx.prior.close) / 2:
        return None
    return Trigger("gap_hold_long", trigger.style, "long", trigger.level, trigger.stop_ref,
                   ["Gapped up 3%+ and held half the gap through the opening range", *trigger.reasons])


def report(name: str, results, split: datetime) -> None:
    def stat(rs):
        n = len(rs)
        if not n:
            return "n=0"
        m = sum(rs) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
        return f"{m:+.3f}R  n={n:<5d} se={sd / math.sqrt(n):.3f}  win={sum(1 for x in rs if x > 0) / n:.0%}"
    rs = sorted(results, key=lambda r: r.entered_at)
    early = [float(r.r_multiple) for r in rs if r.entered_at < split]
    late = [float(r.r_multiple) for r in rs if r.entered_at >= split]
    targets = sum(1 for r in rs if r.outcome == "target") / len(rs) if rs else 0
    print(f"\n{name}\n  earlier   : {stat(early)}\n  held back : {stat(late)}\n  target hit overall: {targets:.0%}")
    years: dict[int, list[float]] = defaultdict(list)
    for r in rs:
        years[r.entered_at.year].append(float(r.r_multiple))
    print("  by year   : " + "  ".join(f"{y}:{sum(v) / len(v):+.2f}({len(v)})" for y, v in sorted(years.items())))
    ok = (len(early) + len(late) >= 100 and early and late and sum(early) / len(early) >= 0.05
          and sum(late) / len(late) > 0)
    print(f"  clears the live gate: {'YES' if ok else 'no'}")


async def main(kind: str) -> None:
    settings = load_settings()
    members = Universe(make_engine(results_database(settings))).load()
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    found: dict[str, list] = defaultdict(list)
    if kind == "swing":
        start, end = window("base_breakout_long", now)
        symbols = pick_symbols(members, "base_breakout_long")
        for i in range(0, len(symbols), CHUNK):
            chunk = symbols[i: i + CHUNK]
            daily = await cache.get(chunk, "1Day", start - DAILY_WARMUP, end)
            for symbol in chunk:
                for setup, rs in replay_swing_idea(symbol, daily.get(symbol, []), settings).items():
                    found[setup] += [r for r in rs if r.entered_at >= start]
            if (i // CHUNK) % 20 == 0:
                print(f"{min(i + CHUNK, len(symbols))}/{len(symbols)}", flush=True)
        for setup in ("pullback_50_long", "squeeze_long"):
            report(setup, found[setup], SWING_SPLIT)
        return
    SETUPS["gap_hold_long"] = gap_hold_long
    start, end = window("orb_long", now)
    liquid = pick_symbols(members, "orb_long")[:INTRADAY_SYMBOLS]
    known = {m.symbol for m in members}
    cached = {p.stem for p in (REPO_ROOT / "data" / "bars" / "1Min").glob("*.parquet")} & known
    symbols = [*liquid, *sorted(cached - set(liquid))]
    # first_trigger_bar treats any "orb*" name as an opening range breakout, then the rule above confirms
    SETUPS["orb_gap_hold_long"] = gap_hold_long
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i: i + CHUNK]
        daily = await cache.get(chunk, "1Day", start - DAILY_WARMUP, end)
        minutes = await cache.get(chunk, "1Min", start - INTRADAY_WARMUP, end)
        for symbol in chunk:
            found_here = replay_intraday("orb_gap_hold_long", symbol, minutes.get(symbol, []), daily.get(symbol, []),
                                         settings, min_gap_pct=Decimal(GAP_PCT))
            found["gap_hold_long"] += [r for r in found_here if r.entered_at >= start]
        print(f"{min(i + CHUNK, len(symbols))}/{len(symbols)}", flush=True)
    report("gap_hold_long", found["gap_hold_long"], INTRADAY_SPLIT)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
