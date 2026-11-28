"""Downloads daily bars for delisted US stocks from Alpaca, so tests can include the losers that
vanished. Read-only: one GET for the list, then history into the local bar cache.

    .venv/bin/python -m spikes.delisted_fetch

Writes data/inactive_symbols.txt (the symbols that have bars from 2016 on)."""
import asyncio
import re
from datetime import datetime, timezone

import httpx

from mytrader.backtest.runner import CHUNK
from mytrader.config import REPO_ROOT, load_settings
from mytrader.engine.bar_cache import BarCache
from mytrader.providers.alpaca import AlpacaProvider
from mytrader.providers.alpaca_assets import LIVE_URL, PAPER_URL

START = datetime(2016, 1, 1, tzinfo=timezone.utc)
SYMBOL = re.compile(r"^[A-Z]{1,5}$")  # plain tickers only: no warrants, units or rights


async def inactive(settings) -> list[str]:
    headers = {"APCA-API-KEY-ID": settings.alpaca_api_key, "APCA-API-SECRET-KEY": settings.alpaca_api_secret}
    async with httpx.AsyncClient(timeout=60) as client:
        for host in (LIVE_URL, PAPER_URL):
            r = await client.get(f"{host}/v2/assets", params={"status": "inactive", "asset_class": "us_equity"}, headers=headers)
            if r.status_code == 200:
                return sorted({a["symbol"] for a in r.json() if SYMBOL.match(a.get("symbol") or "")})
    raise SystemExit("Alpaca refused the asset list")


async def main() -> None:
    settings = load_settings()
    symbols = await inactive(settings)
    print(f"{len(symbols)} inactive tickers listed", flush=True)
    provider = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed)
    cache = BarCache(REPO_ROOT / "data" / "bars", provider)
    now = datetime.now(timezone.utc)
    have = []
    for i in range(0, len(symbols), CHUNK):
        chunk = symbols[i: i + CHUNK]
        try:
            bars = await cache.get(chunk, "1Day", START, now)
        except Exception as exc:  # noqa: BLE001 - one bad batch must not end the download
            print("batch failed:", type(exc).__name__, flush=True)
            continue
        have += [s for s in chunk if len(bars.get(s, [])) >= 300]
        if (i // CHUNK) % 20 == 0:
            print(f"{min(i + CHUNK, len(symbols))}/{len(symbols)}  usable so far {len(have)}", flush=True)
    (REPO_ROOT / "data" / "inactive_symbols.txt").write_text("\n".join(have))
    print(f"{len(have)} delisted tickers with at least 300 days of bars")


if __name__ == "__main__":
    asyncio.run(main())
