"""python -m mytrader.backtest --setup all: test setups on history and record the results.

Reads market data only. Run from backend/. A setup with no edge stays off, which is a valid
outcome."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone

from mytrader.backtest.runner import run_backtest
from mytrader.backtest.stats import summarize
from mytrader.config import REPO_ROOT, load_settings
from mytrader.db import Base, make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.setup_stats import MIN_TRADES, is_live_allowed, save_stats
from mytrader.engine.setups import SETUPS
from mytrader.engine.universe import Universe, UniverseMember, build_universe
from mytrader.providers.alpaca import AlpacaProvider
from mytrader.providers.alpaca_assets import AlpacaAssets

INTRADAY_SYMBOLS = 100
INTRADAY_DAYS = 365
SWING_START = datetime(2016, 1, 1, tzinfo=timezone.utc)
UNIVERSE_DAYS = 45


def pick_symbols(members: list[UniverseMember], setup: str) -> list[str]:
    ranked = sorted(members, key=lambda m: m.avg_dollar_volume, reverse=True)
    symbols = [m.symbol for m in ranked]
    return symbols if setup.startswith("base") else symbols[:INTRADAY_SYMBOLS]


def window(setup: str, now: datetime) -> tuple[datetime, datetime]:
    if setup.startswith("base"):
        return SWING_START, now
    return now - timedelta(days=INTRADAY_DAYS), now


async def _members(settings, engine, cache: BarCache, now: datetime) -> list[UniverseMember]:
    universe = Universe(engine)
    members = universe.load()
    if members:
        return members
    assets = await AlpacaAssets(settings.alpaca_api_key, settings.alpaca_api_secret).list_tradable()
    print(f"Building the universe from {len(assets)} assets...", flush=True)
    bars = await cache.get([a.symbol for a in assets], "1Day", now - timedelta(days=UNIVERSE_DAYS),
                           now - timedelta(days=1))
    members = build_universe(assets, bars, settings)
    universe.save(members)
    return members


async def main(setups: list[str]) -> None:
    settings = load_settings()
    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    members = await _members(settings, engine, cache, now)
    print(f"Universe: {len(members)} symbols", flush=True)
    for setup in setups:
        start, end = window(setup, now)
        results = await run_backtest(setup, pick_symbols(members, setup), start, end, cache, settings)
        stats = summarize(results)
        save_stats(engine, setup, stats)
        print(
            f"{setup}: {stats.trades} trades, win {stats.win_rate:.1%}, "
            f"avg win {stats.avg_win_r:.2f}R, avg loss {stats.avg_loss_r:.2f}R, "
            f"expectancy {stats.expectancy_r:.3f}R, max drawdown {stats.max_drawdown_r:.1f}R, "
            f"live: {'yes' if is_live_allowed(engine, setup) else f'no (needs {MIN_TRADES}+ trades and an edge)'}",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", default="all", choices=["all", *SETUPS])
    args = parser.parse_args()
    asyncio.run(main(list(SETUPS) if args.setup == "all" else [args.setup]))
