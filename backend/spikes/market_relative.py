"""The stricter comparison. Every result is measured against buying all liquid stocks for the same
days, and the monthly rankings and a sector-ETF rotation are tested.

    .venv/bin/python -m spikes.market_relative

Earlier period is before 2024, held back is 2024 on. Today's survivors only, so every figure runs a
little optimistic. Saves nothing to the app."""
import asyncio
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from mytrader.backtest.__main__ import pick_symbols, results_database
from mytrader.backtest.runner import CHUNK, DAILY_WARMUP
from mytrader.config import REPO_ROOT, load_settings
from mytrader.db import make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.universe import MIN_AVG_DOLLAR_VOLUME, MIN_PRICE, Universe
from mytrader.providers.alpaca import AlpacaProvider
from spikes.anomalies import COST, exits, rsi

START = datetime(2016, 1, 1, tzinfo=timezone.utc)
SPLIT = pd.Timestamp("2024-01-01", tz="UTC")
SECTORS = ["XLK", "XLF", "XLV", "XLE", "XLY", "XLP", "XLI", "XLU", "XLB"]
MONTH_COST = 0.002  # round trip on a whole portfolio turned over each month


def frame(bars) -> pd.DataFrame:
    return pd.DataFrame({"ts": [b.ts for b in bars],
                         **{k: [float(getattr(b, k)) for b in bars] for k in ("open", "high", "low", "close", "volume")}})


def se_t(xs):
    n = len(xs)
    if n < 2:
        return 0.0, 0.0
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m, (m / (sd / math.sqrt(n)) if sd else 0.0)


def line(label, xs, unit=100):
    m, t = se_t(xs)
    return f"{label}: {m * unit:+.2f}%  n={len(xs)}  t={t:+.1f}"


async def main() -> None:
    settings = load_settings()
    members = Universe(make_engine(results_database(settings))).load()
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    symbols = pick_symbols(members, "base_breakout_long")
    if "--delisted" in sys.argv:  # add the stocks that vanished, to remove survivorship bias
        extra = (REPO_ROOT / "data" / "inactive_symbols.txt").read_text().split()
        symbols = symbols + [x for x in extra if x not in set(symbols)]
        print(f"{len(extra)} delisted tickers added", flush=True)
    ew_sum: dict = defaultdict(float)
    ew_n: dict = defaultdict(int)
    trades: dict[str, list] = defaultdict(list)  # name -> (entry_ts, exit_ts, ret)
    rank_rows: list = []
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i: i + CHUNK]
        daily = await cache.get(chunk, "1Day", START - DAILY_WARMUP, now)
        for s in chunk:
            bars = sorted(daily.get(s, []), key=lambda b: b.ts)
            if len(bars) < 300:
                continue
            df = frame(bars)
            c = df.close
            liquid = (((c * df.volume).rolling(20).mean() >= float(MIN_AVG_DOLLAR_VOLUME)) & (c > float(MIN_PRICE))).to_numpy()
            ret = c.pct_change().to_numpy()
            ts = df.ts.to_numpy()
            for k in np.flatnonzero(liquid & np.isfinite(ret)):
                ew_sum[ts[k]] += ret[k]
                ew_n[ts[k]] += 1
            o, cc = df.open.to_numpy(), c.to_numpy()
            sma200, sma5 = c.rolling(200).mean(), c.rolling(5).mean().to_numpy()
            r2 = rsi(c, 2)
            near = (c >= df.high.rolling(252).max() * 0.98) & pd.Series(liquid)
            fresh_near = (near & ~near.shift(1, fill_value=False)).to_numpy()
            rsi_sig = ((r2 < 10) & (c > sma200) & pd.Series(liquid)).fillna(False).to_numpy()
            for name, mask, days, rule in (("RSI(2) below 10", rsi_sig, 10, "sma5"),
                                           ("New 52-week high, hold 20d", fresh_near, 20, "fixed")):
                for e, x in exits(np.flatnonzero(mask), o, cc, sma5, days, rule):
                    if o[e] > 0:
                        trades[name].append((ts[e], ts[x], cc[x] / o[e] - 1 - COST))
            # month-end cross-section for the rankings
            month = pd.Series(pd.to_datetime(df.ts, utc=True).dt.to_period("M"))
            last = month != month.shift(-1)
            idx = np.flatnonzero(last.to_numpy())
            hi252 = df.high.rolling(252).max().to_numpy()
            for a, b in zip(idx[:-1], idx[1:]):
                if a < 252 or not liquid[a]:
                    continue
                rank_rows.append((month.iloc[a], s, cc[a - 21] / cc[a - 252] - 1, cc[a] / hi252[a], cc[b] / cc[a] - 1))
        print(f"{min(i + CHUNK, len(symbols))}/{len(symbols)}", flush=True)

    dates = sorted(ew_sum)
    ew = pd.Series([ew_sum[d] / ew_n[d] for d in dates], index=pd.to_datetime(dates, utc=True))
    index = (1 + ew).cumprod()

    def market_over(e, x):
        a, b = pd.Timestamp(e), pd.Timestamp(x)
        a = a if a.tzinfo else a.tz_localize("UTC")
        b = b if b.tzinfo else b.tz_localize("UTC")
        before = index[index.index < a]
        base = before.iloc[-1] if len(before) else 1.0
        upto = index[index.index <= b]
        return upto.iloc[-1] / base - 1 if len(upto) else 0.0

    print("\n=== Short-term patterns against buying all liquid stocks for the same days ===")
    for name, ts in trades.items():
        rows = [(pd.Timestamp(e), r, r - market_over(e, x)) for e, x, r in ts if pd.Timestamp(e).tz_localize("UTC") >= pd.Timestamp(START)] \
            if pd.Timestamp(ts[0][0]).tzinfo is None else \
            [(pd.Timestamp(e), r, r - market_over(e, x)) for e, x, r in ts if pd.Timestamp(e) >= pd.Timestamp(START)]
        for label, sel in (("earlier", lambda t: t < SPLIT), ("held back", lambda t: t >= SPLIT)):
            part = [(r, ex) for t, r, ex in rows if sel(t if t.tzinfo else t.tz_localize("UTC"))]
            print(f"{name:30s} {label:9s} " + line("raw", [p[0] for p in part]) + "   " + line("vs market", [p[1] for p in part]))

    print("\n=== Monthly rankings, long the top tenth, equal weight, held a month ===")
    r = pd.DataFrame(rank_rows, columns=["month", "sym", "mom", "near", "fwd"])
    r["month"] = r.month.dt.to_timestamp()
    out = {}
    for name, key in (("12-1 month momentum", "mom"), ("Closeness to 52-week high", "near")):
        pm = []
        for m, g in r.groupby("month"):
            if len(g) < 100:
                continue
            cut = g[key].quantile(0.9)
            top = g[g[key] >= cut].fwd.mean() - MONTH_COST
            pm.append((m, top, g.fwd.mean(), top - g.fwd.mean()))
        out[name] = pd.DataFrame(pm, columns=["m", "top", "all", "ex"]).set_index("m")
        for label, d in (("earlier", out[name][out[name].index < SPLIT.tz_localize(None)]),
                         ("held back", out[name][out[name].index >= SPLIT.tz_localize(None)])):
            print(f"{name:28s} {label:9s} " + line("top tenth", d.top.tolist()) + "   " + line("vs all stocks", d.ex.tolist()))
        yr = out[name].groupby(out[name].index.year).ex.mean()
        print("   excess by year: " + "  ".join(f"{y}:{v * 100:+.2f}%" for y, v in yr.items()))

    print("\n=== Sector ETF rotation: top 3 of 9 by 6-month return, monthly ===")
    etf = await cache.get(SECTORS + ["SPY"], "1Day", START - DAILY_WARMUP, now)
    px = pd.DataFrame({s: pd.Series([float(b.close) for b in sorted(v, key=lambda b: b.ts)],
                                     index=pd.to_datetime([b.ts for b in sorted(v, key=lambda b: b.ts)], utc=True))
                       for s, v in etf.items() if v}).sort_index()
    me = px.resample("ME").last().dropna(how="all")
    mret = me.pct_change()
    six = me.pct_change(6)
    sma10 = me.rolling(10).mean()
    res = []
    for k in range(7, len(me) - 1):
        d = me.index[k]
        pick = six.loc[d, SECTORS].dropna().nlargest(3).index
        nxt = mret.iloc[k + 1]
        rot = nxt[pick].mean() - MONTH_COST / 4
        trend = [s for s in pick if me.loc[d, s] > sma10.loc[d, s]]
        filt = (sum(nxt[s] for s in trend) / 3) if trend else 0.0
        res.append((me.index[k + 1], rot, filt, nxt["SPY"], nxt[SECTORS].mean()))
    t = pd.DataFrame(res, columns=["m", "rotation", "rot_trend", "spy", "ew_sectors"]).set_index("m")
    for label, d in (("earlier", t[t.index < SPLIT]), ("held back", t[t.index >= SPLIT]), ("all", t)):
        def stats(col):
            g = (1 + d[col]).prod() ** (12 / len(d)) - 1
            vol = d[col].std() * math.sqrt(12)
            eq = (1 + d[col]).cumprod()
            dd = (eq / eq.cummax() - 1).min()
            return f"{g * 100:+.1f}%/yr vol {vol * 100:.0f}% maxDD {dd * 100:.0f}%"
        print(f"{label:9s} n={len(d)}  rotation: {stats('rotation')} | with trend filter: {stats('rot_trend')} "
              f"| SPY: {stats('spy')} | all 9 sectors: {stats('ew_sectors')}")


if __name__ == "__main__":
    asyncio.run(main())
