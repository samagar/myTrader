"""python -m mytrader.backtest --setup all: test setups on history and record the results.

Reads market data only. Run from backend/. A setup with no edge stays off, which is a valid
outcome."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone

from mytrader.backtest.runner import run_backtest
from mytrader.backtest.stats import summarize
from mytrader.config import REPO_ROOT, load_settings
from mytrader.container import database_url
from mytrader.db import Base, make_engine
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.setup_stats import MIN_TRADES, is_live_allowed, save_stats
from mytrader.engine.setups import SETUPS
from mytrader.engine.universe import Universe, UniverseMember, refresh_universe
from mytrader.providers.alpaca import AlpacaProvider
from mytrader.providers.alpaca_assets import AlpacaAssets

INTRADAY_SYMBOLS = 100
INTRADAY_DAYS = 365
SWING_START = datetime(2016, 1, 1, tzinfo=timezone.utc)


def results_database(settings) -> str:
    """The app's own database, wherever this is run from: the gate reads results there."""
    return database_url(settings.database_url)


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
    print("Building the universe...", flush=True)
    assets = AlpacaAssets(settings.alpaca_api_key, settings.alpaca_api_secret)
    return await refresh_universe(universe, assets, cache, settings, now)


async def main(setups: list[str]) -> None:
    settings = load_settings()
    engine = make_engine(results_database(settings))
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
