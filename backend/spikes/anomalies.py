"""Well-known daily-bar patterns, tested the plain way: signal at a close, buy the next open, exit
by the rule, 0.10% round-trip cost. Compared with buying any liquid stock for the same days.

    .venv/bin/python -m spikes.anomalies

Earlier period is before 2024, held back is 2024 on. Today's survivors only, so results run a
little optimistic. Saves nothing to the app."""
import asyncio
import math
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from mytrader.backtest.__main__ import pick_symbols, results_database
from mytrader.backtest.runner import CHUNK, DAILY_WARMUP
from mytrader.config import REPO_ROOT, load_settings
from mytrader.db import make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.universe import MIN_AVG_DOLLAR_VOLUME, MIN_PRICE
from mytrader.engine.universe import Universe
from mytrader.providers.alpaca import AlpacaProvider

COST = 0.001
SPLIT = pd.Timestamp("2024-01-01", tz="UTC")
START = datetime(2016, 1, 1, tzinfo=timezone.utc)


def rsi(c: pd.Series, n: int) -> pd.Series:
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def exits(entry_idx: np.ndarray, o, c, sma5, max_days: int, rule: str) -> list[tuple[int, int]]:
    """(entry bar, exit bar) pairs. Entry is the open of the bar after the signal."""
    out, busy = [], -1
    for s in entry_idx:
        e = s + 1
        if e >= len(o) or e <= busy:
            continue
        x = min(e + max_days, len(o) - 1)
        if rule == "sma5":
            for k in range(e, x + 1):
                if c[k] > sma5[k]:
                    x = k
                    break
        busy = x
        out.append((e, x))
    return out


def trades_for(df: pd.DataFrame) -> dict[str, list]:
    o, c, h, v = (df[k].to_numpy(float) for k in ("open", "close", "high", "volume"))
    cs = df.close
    sma200, sma5 = cs.rolling(200).mean(), cs.rolling(5).mean()
    liquid = ((cs * df.volume).rolling(20).mean() >= float(MIN_AVG_DOLLAR_VOLUME)) & (cs > float(MIN_PRICE))
    r2 = rsi(cs, 2)
    hi252 = df.high.rolling(252).max()
    near = (cs >= hi252 * 0.98) & liquid
    new_near = near & ~near.shift(1, fill_value=False)
    down3 = (cs < cs.shift(1)) & (cs.shift(1) < cs.shift(2)) & (cs.shift(2) < cs.shift(3))
    sigs = {
        "rsi2_oversold (RSI2<10, above 200d, exit over 5d avg, max 10d)": (((r2 < 10) & (cs > sma200) & liquid), 10, "sma5"),
        "three_down_closes (above 200d, hold 3d)": ((down3 & (cs > sma200) & liquid), 3, "fixed"),
        "near_52w_high (first day within 2%, hold 20d)": (new_near, 20, "fixed"),
        "baseline (any liquid stock, every 5th day, hold 5d)": ((liquid & (np.arange(len(df)) % 5 == 0)), 5, "fixed"),
    }
    ts = df.ts.to_numpy()
    out = {}
    for name, (mask, days, rule) in sigs.items():
        idx = np.flatnonzero(mask.fillna(False).to_numpy())
        out[name] = [(ts[e], c[x] / o[e] - 1 - COST) for e, x in exits(idx, o, c, sma5.to_numpy(), days, rule)
                     if o[e] > 0]
    return out


def stat(xs):
    n = len(xs)
    if not n:
        return "n=0"
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) if n > 1 else 0.0
    return f"{m * 100:+.2f}%  n={n:<6d} se={sd / math.sqrt(n) * 100:.3f}  win={sum(1 for x in xs if x > 0) / n:.0%}"


async def main() -> None:
    settings = load_settings()
    members = Universe(make_engine(results_database(settings))).load()
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    symbols = pick_symbols(members, "base_breakout_long")
    found: dict[str, list] = defaultdict(list)
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i: i + CHUNK]
        daily = await cache.get(chunk, "1Day", START - DAILY_WARMUP, now)
        for s in chunk:
            bars = sorted(daily.get(s, []), key=lambda b: b.ts)
            if len(bars) < 300:
                continue
            df = pd.DataFrame({"ts": [b.ts for b in bars],
                               **{k: [float(getattr(b, k)) for b in bars] for k in ("open", "high", "low", "close", "volume")}})
            for name, ts in trades_for(df).items():
                found[name] += [t for t in ts if pd.Timestamp(t[0]) >= pd.Timestamp(START)]
    for name, ts in found.items():
        early = [r for t, r in ts if pd.Timestamp(t) < SPLIT]
        late = [r for t, r in ts if pd.Timestamp(t) >= SPLIT]
        years = defaultdict(list)
        for t, r in ts:
            years[pd.Timestamp(t).year].append(r)
        print(f"\n{name}\n  earlier   : {stat(early)}\n  held back : {stat(late)}")
        print("  by year   : " + "  ".join(f"{y}:{sum(v) / len(v) * 100:+.2f}%" for y, v in sorted(years.items())))


if __name__ == "__main__":
    asyncio.run(main())
