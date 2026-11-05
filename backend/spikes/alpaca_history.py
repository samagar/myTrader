"""Spike: what does a free Alpaca plan give us? Prints a plain yes/no per check.

Run from backend/:   .venv/bin/python -m spikes.alpaca_history
Reads ALPACA_API_KEY and ALPACA_API_SECRET from the repo-root .env. Data endpoints
only; read-only.
"""
from __future__ import annotations

import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


def load_keys() -> tuple[str, str]:
    vals = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    key, secret = vals.get("ALPACA_API_KEY"), vals.get("ALPACA_API_SECRET")
    if not key or not secret:
        raise SystemExit(
            f"ALPACA_API_KEY and ALPACA_API_SECRET must be set in {ENV_PATH} (git-ignored). "
            "See .env.example."
        )
    return key, secret


def yn(ok: bool) -> str:
    return "YES" if ok else "NO"


def bars_check(client, feed, minutes_ago: int) -> tuple[bool, str]:
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    end = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    req = StockBarsRequest(
        symbol_or_symbols="SPY", timeframe=TimeFrame.Minute,
        start=end - timedelta(days=5), end=end, feed=feed, limit=50,
    )
    try:
        data = client.get_stock_bars(req)
        n = len(data.data.get("SPY", []))
        return n > 0, f"{n} bars returned"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:160]}"


def stream_check(key: str, secret: str, feed) -> tuple[bool, str]:
    from alpaca.data.live import StockDataStream

    stream = StockDataStream(key, secret, feed=feed)
    err: list[str] = []

    async def handler(_bar) -> None:
        pass

    stream.subscribe_bars(handler, "SPY")

    def target() -> None:
        try:
            stream.run()
        except Exception as exc:
            err.append(f"{type(exc).__name__}: {str(exc)[:120]}")

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(8)
    try:
        stream.stop()
    except Exception:
        pass
    return (not err), (err[0] if err else "connected and subscribed with no error within 8s")


def main() -> int:
    key, secret = load_keys()
    from alpaca.data.enums import DataFeed
    from alpaca.data.historical import StockHistoricalDataClient

    client = StockHistoricalDataClient(key, secret)
    print("Alpaca free-plan check (SPY, 1-minute bars)\n")
    for label, feed, mins in (
        ("SIP bars ending 20 min ago", DataFeed.SIP, 20),
        ("SIP bars ending 5 min ago", DataFeed.SIP, 5),
        ("IEX bars ending 5 min ago (baseline)", DataFeed.IEX, 5),
    ):
        ok, detail = bars_check(client, feed, mins)
        print(f"{yn(ok):4} {label}: {detail}")
    ok, detail = stream_check(key, secret, DataFeed.IEX)
    print(f"{yn(ok):4} Live stream on iex: {detail}")
    ok, detail = stream_check(key, secret, DataFeed.SIP)
    print(f"{yn(ok):4} Live stream on sip: {detail}")
    print("\nNote: if markets are closed, 'no bars' can mean closed, not blocked; "
          "rerun during US market hours. The SIP stream may be rejected asynchronously "
          "(logged, not raised), so treat that line as indicative only.")
    print("Full-market plan price: not available via API; read it at https://alpaca.markets/data")
    return 0


if __name__ == "__main__":
    sys.exit(main())
