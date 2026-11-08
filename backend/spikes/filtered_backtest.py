"""Replays setups with the live filters and writes every trade to a CSV for study. Saves nothing
to the app, so the gate is untouched.

    .venv/bin/python -m spikes.filtered_backtest intraday out.csv
    .venv/bin/python -m spikes.filtered_backtest swing out.csv

Intraday covers the most liquid names on every session, and any other name with minute bars
cached on sessions it gapped 3% or more, as the in-play list would. Swing covers the universe."""
import asyncio
import csv
import sys
from datetime import datetime, timezone
from decimal import Decimal

from mytrader.backtest.__main__ import INTRADAY_SYMBOLS, pick_symbols, results_database, window
from mytrader.backtest.market import HistoricalMarket
from mytrader.backtest.runner import CHUNK, DAILY_WARMUP, INTRADAY_WARMUP, replay_intraday, replay_swing
from mytrader.config import REPO_ROOT, load_settings
from mytrader.db import make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.regime import INDEXES
from mytrader.engine.scanner import GAP_PCT
from mytrader.engine.setups import SETUPS
from mytrader.engine.universe import Universe
from mytrader.providers.alpaca import AlpacaProvider

INTRADAY = [s for s in SETUPS if not s.startswith("base")]
SWING = [s for s in SETUPS if s.startswith("base")]
FIELDS = ["setup", "symbol", "entered_at", "r", "outcome", "score", "gap_pct", "tilt", "ma50", "rsi"]


def row(setup, symbol, r) -> list:
    return [setup, symbol, r.entered_at.isoformat(), r.r_multiple, r.outcome, r.score, r.gap_pct, r.tilt, r.ma50, r.rsi]


async def main(kind: str, path: str) -> None:
    settings = load_settings()
    members = Universe(make_engine(results_database(settings))).load()
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    setups = INTRADAY if kind == "intraday" else SWING
    start, end = window(setups[0], now)
    daily_start = start - DAILY_WARMUP
    index_daily = await cache.get(INDEXES, "1Day", daily_start, end)
    index_minutes = {} if kind == "swing" else await cache.get(INDEXES, "1Min", start - INTRADAY_WARMUP, end)
    market = HistoricalMarket(index_daily, index_minutes)

    liquid = pick_symbols(members, setups[0])[:INTRADAY_SYMBOLS] if kind == "intraday" else []
    if kind == "intraday":
        known = {m.symbol for m in members}
        cached = {p.stem for p in (REPO_ROOT / "data" / "bars" / "1Min").glob("*.parquet")} & known
        symbols = [*liquid, *sorted(cached - set(liquid))]
    else:
        symbols = pick_symbols(members, setups[0])
    with open(path, "w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIELDS)
        for i in range(0, len(symbols), CHUNK):
            chunk = symbols[i: i + CHUNK]
            daily = await cache.get(chunk, "1Day", daily_start, end)
            minutes = await cache.get(chunk, "1Min", start - INTRADAY_WARMUP, end) if kind == "intraday" else {}
            for symbol in chunk:
                for setup in setups:
                    if kind == "swing":
                        found = replay_swing(setup, symbol, daily.get(symbol, []), settings, market)
                    else:
                        gap = None if symbol in liquid else Decimal(GAP_PCT)
                        found = replay_intraday(setup, symbol, minutes.get(symbol, []), daily.get(symbol, []),
                                                settings, market=market, min_gap_pct=gap)
                    writer.writerows(row(setup, symbol, r) for r in found if r.entered_at >= start)
            out.flush()
            print(f"{min(i + CHUNK, len(symbols))}/{len(symbols)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
