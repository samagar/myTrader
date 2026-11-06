"""Alpaca market data: snapshot quotes, an IEX live stream, and bars. Read-only (data endpoints).

Free-plan facts (live check 2026-11-05, docs/spikes/2026-phase-1-connections.md section 6):
SIP bars older than ~15 minutes work; recent SIP bars are refused; IEX bars and the IEX stream
work; the SIP stream is refused. So recent history falls back to IEX.
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from mytrader.models import Bar, Quote
from mytrader.providers.base import ProviderError

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
# Library log text that means the stream can never work with these keys/plan.
_FATAL_STREAM_TEXT = ("auth failed", "failed to authenticate", "forbidden", "not authenticated",
                      "insufficient subscription")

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


class FatalProviderError(ProviderError):
    """Keys or plan rejected: retrying will not help."""


MOVERS_TOP = 25


class BadRequest(ProviderError):
    """Alpaca refused the request itself: for a snapshot, a symbol format it doesn't accept."""


def _wrap(exc: Exception) -> ProviderError:
    """Turn an alpaca-py failure into a ProviderError that never contains key material."""
    if isinstance(exc, ProviderError):
        return exc
    status = getattr(exc, "status_code", None)
    if status in (401, 403):
        text = str(exc).lower()
        if "subscription" in text:
            return FatalProviderError(f"Alpaca data request refused by your plan (HTTP {status}).")
        return FatalProviderError(
            f"Alpaca rejected the API keys (HTTP {status}). Check ALPACA_API_KEY and "
            "ALPACA_API_SECRET in .env."
        )
    if status == 400:
        return BadRequest("Alpaca request failed (HTTP 400).")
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
        screener: Any = None,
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
        self._screener = screener
        self._rejected: set[str] = set()  # symbols Alpaca refuses, such as Robinhood's "ABCD^"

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
        snaps = await self._snapshots([s for s in symbols if s not in self._rejected])
        out: dict[str, Quote] = {}
        today_ny = self._clock().astimezone(NY).date()
        for sym, snap in snaps.items():
            trade = getattr(snap, "latest_trade", None)
            prior = self._prior_close(snap, today_ny)
            if trade is None or prior is None:
                log.warning("Alpaca returned an incomplete snapshot for %s; skipping it", sym)
                continue
            out[sym] = Quote(sym, _dec(trade.price), prior, _utc(trade.timestamp))
        return out

    async def get_movers(self) -> list[str]:
        """Today's biggest gainers and losers from the data screener."""
        from alpaca.data.historical.screener import ScreenerClient
        from alpaca.data.requests import MarketMoversRequest

        client = self._screener or ScreenerClient(self._key, self._secret)
        movers = await self._call(client.get_market_movers, MarketMoversRequest(top=MOVERS_TOP))
        return [m.symbol for m in [*movers.gainers, *movers.losers]]

    async def _snapshots(self, symbols: list[str]) -> dict[str, Any]:
        """One bad symbol fails a whole request, so halve a refused batch until it's isolated."""
        if not symbols:
            return {}
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockSnapshotRequest

        req = StockSnapshotRequest(symbol_or_symbols=symbols, feed=DataFeed.IEX)
        try:
            return await self._call(self._data().get_stock_snapshot, req)
        except BadRequest:
            if len(symbols) == 1:
                self._rejected.add(symbols[0])
                log.warning("Alpaca refused symbol %s; it will show no price", symbols[0])
                return {}
        half = len(symbols) // 2
        return {**await self._snapshots(symbols[:half]), **await self._snapshots(symbols[half:])}

    @staticmethod
    def _prior_close(snap: Any, today_ny) -> Decimal | None:
        """daily_bar is the latest daily bar. If it is from an earlier New York date (pre-market,
        weekend, holiday) it is the last completed session, so its close is the prior close;
        if it is today's, the prior close is previous_daily_bar's."""
        daily = getattr(snap, "daily_bar", None)
        prev = getattr(snap, "previous_daily_bar", None)
        if daily is not None and _utc(daily.timestamp).astimezone(NY).date() < today_ny:
            return _dec(daily.close)
        if prev is not None:
            return _dec(prev.close)
        return None

    # --- bars -------------------------------------------------------------------------
    def _fetch(self, symbols: list[str], timeframe: str, start: datetime, end: datetime, feed: str):
        from alpaca.data.enums import Adjustment, DataFeed
        from alpaca.data.requests import StockBarsRequest

        req = StockBarsRequest(
            symbol_or_symbols=list(symbols), timeframe=_timeframe(timeframe),
            start=start, end=end, feed=DataFeed(feed), adjustment=Adjustment.SPLIT,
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

        class _Watch(logging.Handler):
            """alpaca-py retries auth/plan failures internally and only logs them."""

            def __init__(self) -> None:
                super().__init__(logging.WARNING)
                self.fatal: str | None = None

            def emit(self, record: logging.LogRecord) -> None:
                msg = record.getMessage().lower()
                if self.fatal is None and any(t in msg for t in _FATAL_STREAM_TEXT):
                    self.fatal = (
                        "Alpaca stream refused: "
                        + ("plan does not permit this feed" if "subscription" in msg
                           else "API keys rejected")
                    )
                    stream = state["stream"]
                    if stream is not None:
                        try:
                            stream.stop()
                        except Exception:  # noqa: BLE001
                            pass

        async def supervise() -> None:
            delays = backoff_delays()
            while True:
                watch = _Watch()
                alog = logging.getLogger("alpaca")
                alog.addHandler(watch)
                try:
                    snaps = await self.get_quotes(symbols)
                    prior.update({s: q.prior_close for s, q in snaps.items()})
                    stream = self._new_stream()
                    state["stream"] = stream
                    stream.subscribe_trades(
                        handler, *[s for s in symbols if s not in self._rejected]
                    )
                    await asyncio.to_thread(stream.run)
                    reason = "stream ended unexpectedly"
                except asyncio.CancelledError:
                    raise
                except FatalProviderError:
                    raise
                except Exception as exc:  # noqa: BLE001 - message only, never keys
                    reason = f"{type(exc).__name__}: {str(exc)[:120]}"
                finally:
                    alog.removeHandler(watch)
                if watch.fatal:
                    raise FatalProviderError(watch.fatal)
                log.warning("Alpaca stream down (%s); reconnecting", reason)
                if state["got_data"]:
                    delays, state["got_data"] = backoff_delays(), False
                await self._sleep(next(delays))

        task = asyncio.create_task(supervise())
        getter: asyncio.Future | None = None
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
            if getter is not None:
                getter.cancel()
            task.cancel()
            stream = state["stream"]
            if stream is not None:
                try:
                    stream.stop()
                except Exception:  # noqa: BLE001
                    pass
