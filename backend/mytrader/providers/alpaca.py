"""Alpaca market data: snapshot quotes, an IEX live stream, and bars. Read-only (data endpoints).

Free-plan facts (live check 2026-11-05, docs/spikes/2026-phase-1-connections.md section 6):
SIP bars older than ~15 minutes work; recent SIP bars are refused; IEX bars and the IEX stream
work; the SIP stream is refused. So recent history falls back to IEX.
"""
from __future__ import annotations

import asyncio
import re
import threading
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from mytrader.models import Bar, Quote
from mytrader.providers.base import ProviderError

# Alpaca refuses SIP data newer than 15 minutes on the free plan; keep a 1 minute margin.
SIP_RECENT_CUTOFF = timedelta(minutes=16)
MAX_BACKOFF_S = 30

_TF_RE = re.compile(r"^(\d+)\s*(min|minute|h|hour|d|day|w|week|mo|month)s?$", re.IGNORECASE)


def pick_stream_symbols(
    holdings: list[str], always: list[str], limit: int = 30
) -> tuple[list[str], list[str]]:
    """Return (streamed, polled): `always` symbols first, then holdings up to `limit`."""
    streamed: list[str] = []
    for s in [*always, *holdings]:
        if s not in streamed and len(streamed) < limit:
            streamed.append(s)
    polled: list[str] = []
    for s in holdings:
        if s not in streamed and s not in polled:
            polled.append(s)
    return streamed, polled


def backoff_delays() -> Iterator[int]:
    """1, 2, 4, 8, 16, then 30 seconds forever."""
    d = 1
    while True:
        yield min(d, MAX_BACKOFF_S)
        d *= 2


def _dec(x: Any) -> Decimal:
    return Decimal(str(x))


def _utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def _timeframe(text: str):
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    m = _TF_RE.match(text.strip())
    if not m:
        raise ProviderError(f"unsupported timeframe {text!r}; use e.g. 1Min, 5Min, 1Hour, 1Day")
    unit = {"m": TimeFrameUnit.Minute, "h": TimeFrameUnit.Hour, "d": TimeFrameUnit.Day,
            "w": TimeFrameUnit.Week}.get(m.group(2)[0].lower())
    if m.group(2).lower().startswith("mo"):
        unit = TimeFrameUnit.Month
    return TimeFrame(int(m.group(1)), unit)


def _wrap(exc: Exception) -> ProviderError:
    """Turn an alpaca-py failure into a ProviderError that never contains key material."""
    if isinstance(exc, ProviderError):
        return exc
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        text = str(exc).lower()
        if "subscription" in text:
            return ProviderError(f"Alpaca data request refused by your plan (HTTP {status}).")
        return ProviderError(
            f"Alpaca rejected the API keys (HTTP {status}). Check ALPACA_API_KEY and "
            "ALPACA_API_SECRET in .env."
        )
    if status is not None:
        return ProviderError(f"Alpaca request failed (HTTP {status}).")
    return ProviderError(f"Alpaca request failed ({type(exc).__name__}).")


class AlpacaProvider:
    def __init__(
        self,
        key: str,
        secret: str,
        history_feed: Literal["sip", "iex"] = "sip",
        *,
        client: Any = None,
        clock: Callable[[], datetime] | None = None,
        stream_factory: Callable[[], Any] | None = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
    ) -> None:
        if history_feed not in ("sip", "iex"):
            raise ValueError("history_feed must be 'sip' or 'iex'")
        self._key, self._secret = key, secret
        self._history_feed = history_feed
        self._client = client
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._stream_factory = stream_factory
        self._sleep = sleep

    def __repr__(self) -> str:  # never expose keys
        return f"AlpacaProvider(history_feed={self._history_feed!r})"

    def _data(self):
        if self._client is None:
            from alpaca.data.historical import StockHistoricalDataClient

            self._client = StockHistoricalDataClient(self._key, self._secret)
        return self._client

    async def _call(self, fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as exc:  # noqa: BLE001 - mapped below, no key material kept
            raise _wrap(exc) from None

    # --- quotes -----------------------------------------------------------------------
    async def get_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        if not symbols:
            return {}
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockSnapshotRequest

        req = StockSnapshotRequest(symbol_or_symbols=list(symbols), feed=DataFeed.IEX)
        snaps = await self._call(self._data().get_stock_snapshot, req)
        out: dict[str, Quote] = {}
        for sym, snap in snaps.items():
            trade, prev = snap.latest_trade, snap.previous_daily_bar
            if trade is None or prev is None:
                continue  # no usable data: absent, not an error
            out[sym] = Quote(sym, _dec(trade.price), _dec(prev.close), _utc(trade.timestamp))
        return out

    # --- bars -------------------------------------------------------------------------
    def _fetch(self, symbols: list[str], timeframe: str, start: datetime, end: datetime, feed: str):
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockBarsRequest

        req = StockBarsRequest(
            symbol_or_symbols=list(symbols), timeframe=_timeframe(timeframe),
            start=start, end=end, feed=DataFeed(feed),
        )
        return self._data().get_stock_bars(req).data

    async def get_bars(
        self, symbols: list[str], timeframe: str, start: datetime, end: datetime
    ) -> dict[str, list[Bar]]:
        if not symbols:
            return {}
        start, end = _utc(start), _utc(end)
        if self._history_feed == "iex":
            parts = [("iex", start, end)]
        else:
            cutoff = self._clock() - SIP_RECENT_CUTOFF
            parts = []
            if start <= cutoff:
                parts.append(("sip", start, min(end, cutoff)))
            if end > cutoff:
                parts.append(("iex", max(start, cutoff), end))
        merged: dict[str, dict[datetime, Bar]] = {}
        for feed, s, e in parts:  # SIP first so it wins at the seam
            raw = await self._call(self._fetch, symbols, timeframe, s, e, feed)
            for sym, rows in raw.items():
                slot = merged.setdefault(sym, {})
                for r in rows:
                    ts = _utc(r.timestamp)
                    if ts in slot:
                        continue
                    slot[ts] = Bar(sym, ts, _dec(r.open), _dec(r.high), _dec(r.low),
                                   _dec(r.close), int(r.volume))
        return {sym: [slot[t] for t in sorted(slot)] for sym, slot in merged.items()}

    # --- stream -----------------------------------------------------------------------
    def _new_stream(self):
        if self._stream_factory is not None:
            return self._stream_factory()
        from alpaca.data.enums import DataFeed
        from alpaca.data.live import StockDataStream

        return StockDataStream(self._key, self._secret, feed=DataFeed.IEX)

    async def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]:
        """Live IEX trades as Quotes; reconnects with 1, 2, 4 ... 30 s backoff."""
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Quote] = asyncio.Queue()
        prior: dict[str, Decimal] = {}
        state = {"got_data": False, "stream": None}

        async def handler(trade) -> None:
            pc = prior.get(trade.symbol)
            if pc is None:
                return
            state["got_data"] = True
            q = Quote(trade.symbol, _dec(trade.price), pc, _utc(trade.timestamp))
            loop.call_soon_threadsafe(queue.put_nowait, q)

        async def supervise() -> None:
            delays = backoff_delays()
            while True:
                try:
                    snaps = await self.get_quotes(symbols)
                    prior.update({s: q.prior_close for s, q in snaps.items()})
                    stream = self._new_stream()
                    state["stream"] = stream
                    stream.subscribe_trades(handler, *symbols)
                    await asyncio.to_thread(stream.run)
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001 - reconnect on any failure
                    pass
                if state["got_data"]:
                    delays, state["got_data"] = backoff_delays(), False
                await self._sleep(next(delays))

        task = asyncio.create_task(supervise())
        try:
            while True:
                getter = asyncio.ensure_future(queue.get())
                done, _ = await asyncio.wait({getter, task}, return_when=asyncio.FIRST_COMPLETED)
                if getter in done:
                    yield getter.result()
                else:
                    getter.cancel()
                    task.result()
                    return
        finally:
            task.cancel()
            stream = state["stream"]
            if stream is not None:
                try:
                    stream.stop()
                except Exception:  # noqa: BLE001
                    pass
