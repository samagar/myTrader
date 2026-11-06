"""Alpaca provider tests. Synthetic data only; Alpaca is never called and no keys are read."""
import asyncio
import threading
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from mytrader.providers.alpaca import (
    AlpacaProvider,
    SIP_RECENT_CUTOFF,
    backoff_delays,
    pick_stream_symbols,
)
from mytrader.providers.base import ProviderError

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


def _u(ts):
    # alpaca-py request models may hold naive datetimes (meaning UTC)
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _snap(price, prior, daily_ts=None, daily_close=None):
    """Both bars set. Default: today's session is open (daily_bar dated today)."""
    daily_ts = daily_ts or NOW
    return SimpleNamespace(
        latest_trade=SimpleNamespace(price=price, timestamp=NOW),
        daily_bar=SimpleNamespace(close=daily_close if daily_close is not None else price,
                                  timestamp=daily_ts),
        previous_daily_bar=SimpleNamespace(close=prior, timestamp=daily_ts - timedelta(days=1)),
    )


def _bar(sym, ts, close=100.5):
    return SimpleNamespace(
        symbol=sym, timestamp=ts, open=100.1, high=101.0, low=99.9, close=close, volume=1200
    )


class FakeData:
    """Stands in for StockHistoricalDataClient."""

    def __init__(self, snapshots=None, bars_by_feed=None, error=None):
        self.snapshots = snapshots or {}
        self.bars_by_feed = bars_by_feed or {}
        self.error = error
        self.bar_requests = []

    def get_stock_snapshot(self, req):
        if self.error:
            raise self.error
        return {s: self.snapshots[s] for s in req.symbol_or_symbols if s in self.snapshots}

    def get_stock_bars(self, req):
        if self.error:
            raise self.error
        self.bar_requests.append(req)
        feed = req.feed.value
        rows = [
            b for b in self.bars_by_feed.get(feed, [])
            if _u(req.start) <= b.timestamp <= _u(req.end)
        ]
        return SimpleNamespace(data={"SPY": rows} if rows else {})


def make(data, feed="sip"):
    return AlpacaProvider("k", "s", feed, client=data, clock=lambda: NOW)


@pytest.fixture
def alpaca_with_recorded_snapshot():
    data = FakeData(snapshots={"SPY": _snap(512.34, 509.1)})
    return make(data)


def test_always_symbols_win_then_holdings_fill_to_limit():
    holdings = [f"S{i}" for i in range(40)]
    streamed, polled = pick_stream_symbols(holdings, ["SPY", "QQQ"], limit=30)
    assert streamed[:2] == ["SPY", "QQQ"] and len(streamed) == 30
    assert len(polled) == 12 and not set(streamed) & set(polled)


def test_pick_dedupes_always_and_holdings():
    streamed, polled = pick_stream_symbols(["SPY", "AAA"], ["SPY"], limit=30)
    assert streamed == ["SPY", "AAA"] and polled == []


async def test_snapshot_maps_to_quote(alpaca_with_recorded_snapshot):
    q = (await alpaca_with_recorded_snapshot.get_quotes(["SPY"]))["SPY"]
    assert isinstance(q.price, Decimal) and q.prior_close > 0
    assert q.price == Decimal("512.34") and q.prior_close == Decimal("509.1")
    assert q.ts.tzinfo is not None


async def test_unknown_symbol_is_absent_not_error(alpaca_with_recorded_snapshot):
    assert "ZZZZ" not in await alpaca_with_recorded_snapshot.get_quotes(["SPY", "ZZZZ"])


async def test_bad_keys_raise_clear_error_without_key_material():
    from alpaca.common.exceptions import APIError

    resp = SimpleNamespace(status_code=401, text="unauthorized")
    err = APIError('{"message": "forbidden."}', SimpleNamespace(response=resp))
    p = AlpacaProvider("KEYMATERIAL", "SECRETMATERIAL", "sip", client=FakeData(error=err), clock=lambda: NOW)
    with pytest.raises(ProviderError) as ei:
        await p.get_quotes(["SPY"])
    msg = str(ei.value)
    assert "rejected" in msg and "KEYMATERIAL" not in msg and "SECRETMATERIAL" not in msg


async def test_old_range_is_one_sip_call():
    start = NOW - timedelta(days=3)
    end = NOW - timedelta(hours=1)
    bars = [_bar("SPY", start + timedelta(minutes=i)) for i in range(3)]
    data = FakeData(bars_by_feed={"sip": bars})
    out = await make(data).get_bars(["SPY"], "1Min", start, end)
    assert [r.feed.value for r in data.bar_requests] == ["sip"]
    assert len(out["SPY"]) == 3
    b = out["SPY"][0]
    assert isinstance(b.close, Decimal) and b.close == Decimal("100.5") and b.ts.tzinfo is not None


async def test_recent_range_splits_sip_then_iex_merged_without_duplicates():
    cutoff = NOW - SIP_RECENT_CUTOFF
    start = cutoff - timedelta(minutes=2)
    sip = [_bar("SPY", cutoff - timedelta(minutes=2)), _bar("SPY", cutoff)]
    iex = [_bar("SPY", cutoff, close=99), _bar("SPY", cutoff + timedelta(minutes=1)),
           _bar("SPY", NOW - timedelta(minutes=5))]
    data = FakeData(bars_by_feed={"sip": sip, "iex": iex})
    out = await make(data).get_bars(["SPY"], "1Min", start, NOW)
    reqs = {r.feed.value: r for r in data.bar_requests}
    assert set(reqs) == {"sip", "iex"}
    assert _u(reqs["sip"].end) == cutoff and _u(reqs["iex"].start) == cutoff
    ts = [b.ts for b in out["SPY"]]
    assert ts == sorted(ts) and len(ts) == len(set(ts)) == 4
    assert out["SPY"][1].close == Decimal("100.5")  # SIP wins at the seam


async def test_fully_recent_range_uses_iex_only():
    start = NOW - timedelta(minutes=10)
    data = FakeData(bars_by_feed={"iex": [_bar("SPY", NOW - timedelta(minutes=5))]})
    out = await make(data).get_bars(["SPY"], "1Min", start, NOW)
    assert [r.feed.value for r in data.bar_requests] == ["iex"]
    assert len(out["SPY"]) == 1


async def test_iex_history_feed_never_calls_sip():
    start = NOW - timedelta(days=3)
    data = FakeData(bars_by_feed={"iex": [_bar("SPY", start)]})
    await make(data, feed="iex").get_bars(["SPY"], "1Day", start, NOW - timedelta(hours=1))
    assert [r.feed.value for r in data.bar_requests] == ["iex"]


def test_backoff_delays_1_2_4_capped_at_30():
    it = backoff_delays()
    assert [next(it) for _ in range(8)] == [1, 2, 4, 8, 16, 30, 30, 30]


async def test_stream_reconnects_with_backoff_then_yields_quotes():
    sleeps = []

    async def fake_sleep(d):
        sleeps.append(d)

    attempts = {"n": 0}

    class FakeStream:
        def __init__(self):
            attempts["n"] += 1
            self.n = attempts["n"]

        def subscribe_trades(self, handler, *symbols):
            self.handler = handler

        def run(self):
            if self.n < 3:
                raise ConnectionError("drop")
            asyncio.run(self.handler(SimpleNamespace(symbol="SPY", price=511.0, timestamp=NOW)))

        def stop(self):
            pass

    data = FakeData(snapshots={"SPY": _snap(512.34, 509.1)})
    p = AlpacaProvider("k", "s", "sip", client=data, clock=lambda: NOW,
                       stream_factory=lambda: FakeStream(), sleep=fake_sleep)
    it = p.stream_quotes(["SPY"])
    q = await asyncio.wait_for(it.__anext__(), 5)
    await it.aclose()
    assert sleeps[:2] == [1, 2]
    assert q.symbol == "SPY" and q.price == Decimal("511.0") and q.prior_close == Decimal("509.1")


def _quote_with(snap, now=NOW):
    p = AlpacaProvider("k", "s", "sip", client=FakeData(snapshots={"SPY": snap}), clock=lambda: now)
    return asyncio.run(p.get_quotes(["SPY"]))["SPY"]


def test_prior_close_in_session_uses_previous_daily_bar():
    # Thu 2026-11-05 10:00 ET; daily_bar is today's.
    snap = _snap(512, 509, daily_ts=datetime(2026, 11, 5, 5, 0, tzinfo=timezone.utc), daily_close=511)
    assert _quote_with(snap).prior_close == Decimal("509")


def test_prior_close_pre_market_uses_daily_bar_close():
    now = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)  # 07:00 ET, before the open
    snap = _snap(512, 508, daily_ts=datetime(2026, 11, 4, 5, 0, tzinfo=timezone.utc), daily_close=511)
    assert _quote_with(snap, now).prior_close == Decimal("511")


def test_prior_close_on_weekend_uses_friday_close():
    now = datetime(2026, 11, 7, 17, 0, tzinfo=timezone.utc)  # Saturday
    snap = _snap(512, 508, daily_ts=datetime(2026, 11, 6, 5, 0, tzinfo=timezone.utc), daily_close=511)
    assert _quote_with(snap, now).prior_close == Decimal("511")


async def test_incomplete_snapshot_is_skipped_with_warning(caplog):
    broken = SimpleNamespace(latest_trade=None, daily_bar=None, previous_daily_bar=None)
    data = FakeData(snapshots={"SPY": _snap(512, 509), "AAPL": broken})
    with caplog.at_level("WARNING", logger="mytrader.providers.alpaca"):
        out = await make(data).get_quotes(["SPY", "AAPL", "ZZZZ"])
    assert set(out) == {"SPY"}
    assert any("AAPL" in r.getMessage() for r in caplog.records)
    assert not any("ZZZZ" in r.getMessage() for r in caplog.records)


async def test_stream_bad_keys_raise_out_of_stream():
    from alpaca.common.exceptions import APIError

    resp = SimpleNamespace(status_code=401, text="")
    err = APIError('{"message": "x"}', SimpleNamespace(response=resp))
    p = AlpacaProvider("K", "S", "sip", client=FakeData(error=err), clock=lambda: NOW,
                       stream_factory=lambda: None, sleep=lambda d: asyncio.sleep(0))
    with pytest.raises(ProviderError, match="rejected"):
        await asyncio.wait_for(p.stream_quotes(["SPY"]).__anext__(), 5)


async def test_stream_library_auth_failure_stops_stream_and_raises():
    import logging, threading

    class AuthFailStream:
        def __init__(self):
            self.stopped = threading.Event()

        def subscribe_trades(self, handler, *symbols):
            pass

        def run(self):
            logging.getLogger("alpaca").error("error during websocket communication: auth failed")
            self.stopped.wait(5)

        def stop(self):
            self.stopped.set()

    fs = AuthFailStream()
    data = FakeData(snapshots={"SPY": _snap(512, 509)})
    p = AlpacaProvider("K", "S", "sip", client=data, clock=lambda: NOW, stream_factory=lambda: fs)
    with pytest.raises(ProviderError, match="keys rejected"):
        await asyncio.wait_for(p.stream_quotes(["SPY"]).__anext__(), 5)
    assert fs.stopped.is_set()


async def test_stream_insufficient_subscription_raises():
    import logging

    class NoPlan:
        def subscribe_trades(self, handler, *symbols):
            pass

        def run(self):
            logging.getLogger("alpaca").error("error during websocket communication: insufficient subscription")

        def stop(self):
            pass

    data = FakeData(snapshots={"SPY": _snap(512, 509)})
    p = AlpacaProvider("K", "S", "sip", client=data, clock=lambda: NOW, stream_factory=lambda: NoPlan())
    with pytest.raises(ProviderError, match="plan"):
        await asyncio.wait_for(p.stream_quotes(["SPY"]).__anext__(), 5)


async def test_unexpected_return_of_run_backs_off_and_retries():
    sleeps, runs = [], []

    async def fake_sleep(d):
        sleeps.append(d)

    class Returns:
        def subscribe_trades(self, handler, *symbols):
            pass

        def run(self):
            runs.append(1)

        def stop(self):
            pass

    data = FakeData(snapshots={"SPY": _snap(512, 509)})
    p = AlpacaProvider("K", "S", "sip", client=data, clock=lambda: NOW,
                       stream_factory=lambda: Returns(), sleep=fake_sleep)
    it = p.stream_quotes(["SPY"])
    t = asyncio.ensure_future(it.__anext__())
    for _ in range(100):
        await asyncio.sleep(0.01)
        if len(sleeps) >= 3:
            break
    t.cancel()
    assert sleeps[:3] == [1, 2, 4] and len(runs) >= 3


async def test_backoff_resets_after_data_and_stop_called_on_close():
    sleeps, stopped = [], []

    async def fake_sleep(d):
        sleeps.append(d)
        if len(sleeps) > 6:
            await asyncio.sleep(10)

    n = {"i": 0}

    class S:
        def __init__(self):
            n["i"] += 1
            self.i = n["i"]

        def subscribe_trades(self, handler, *symbols):
            self.handler = handler

        def run(self):
            if self.i == 3:  # fails twice, then delivers data, then drops
                asyncio.run(self.handler(SimpleNamespace(symbol="SPY", price=511.0, timestamp=NOW)))
            elif self.i > 3:
                import time
                time.sleep(0.05)

        def stop(self):
            stopped.append(self.i)

    data = FakeData(snapshots={"SPY": _snap(512, 509)})
    p = AlpacaProvider("K", "S", "sip", client=data, clock=lambda: NOW,
                       stream_factory=lambda: S(), sleep=fake_sleep)
    it = p.stream_quotes(["SPY"])
    await asyncio.wait_for(it.__anext__(), 5)
    for _ in range(100):
        await asyncio.sleep(0.01)
        if len(sleeps) >= 4:
            break
    assert sleeps[:4] == [1, 2, 1, 2]  # reset to 1 after the data-bearing run
    await it.aclose()
    assert stopped


class IdleStream:
    """Connects, then stays quiet until stopped."""

    def __init__(self):
        self.stopped = threading.Event()

    def subscribe_trades(self, handler, *symbols):
        pass

    def run(self):
        self.stopped.wait(5)

    def stop(self):
        self.stopped.set()


async def _other_tasks():
    for _ in range(20):
        await asyncio.sleep(0.005)
    return asyncio.all_tasks() - {asyncio.current_task()}


async def test_cancelling_the_consumer_leaves_no_pending_task():
    data = FakeData(snapshots={"SPY": _snap(512.34, 509.1)})
    p = AlpacaProvider("k", "s", "sip", client=data, clock=lambda: NOW, stream_factory=IdleStream)

    async def consume():
        async for _ in p.stream_quotes(["SPY"]):
            pass

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.02)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await _other_tasks() == set()


async def test_many_stops_do_not_add_up():
    data = FakeData(snapshots={"SPY": _snap(512.34, 509.1)})
    p = AlpacaProvider("k", "s", "sip", client=data, clock=lambda: NOW, stream_factory=IdleStream)

    async def consume():
        async for _ in p.stream_quotes(["SPY"]):
            pass

    for _ in range(3):
        task = asyncio.create_task(consume())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert await _other_tasks() == set()


class RejectingData(FakeData):
    """Alpaca answers 400 to a whole snapshot request if any symbol's format is invalid."""

    def __init__(self, snapshots, rejected):
        super().__init__(snapshots=snapshots)
        self.rejected = set(rejected)
        self.requests = []

    def get_stock_snapshot(self, req):
        from alpaca.common.exceptions import APIError

        self.requests.append(list(req.symbol_or_symbols))
        if self.rejected & set(req.symbol_or_symbols):
            resp = SimpleNamespace(status_code=400, text="")
            raise APIError('{"message": "invalid symbol"}', SimpleNamespace(response=resp))
        return super().get_stock_snapshot(req)


async def test_one_rejected_symbol_does_not_lose_the_other_quotes():
    data = RejectingData({"AAPL": _snap(200, 190), "MSFT": _snap(400, 390)}, {"ABCD^"})
    quotes = await make(data).get_quotes(["AAPL", "ABCD^", "MSFT"])
    assert set(quotes) == {"AAPL", "MSFT"}


async def test_a_rejected_symbol_is_not_requested_again():
    data = RejectingData({"AAPL": _snap(200, 190)}, {"ABCD^"})
    provider = make(data)
    await provider.get_quotes(["AAPL", "ABCD^"])
    data.requests.clear()
    await provider.get_quotes(["AAPL", "ABCD^"])
    assert data.requests == [["AAPL"]]


async def test_a_rejected_symbol_is_logged_by_name(caplog):
    data = RejectingData({"AAPL": _snap(200, 190)}, {"ABCD^"})
    await make(data).get_quotes(["AAPL", "ABCD^"])
    assert "ABCD^" in caplog.text


async def test_stream_does_not_subscribe_a_rejected_symbol():
    data = RejectingData({"AAPL": _snap(200, 190)}, {"ABCD^"})
    subscribed = []

    class Stream:
        def subscribe_trades(self, handler, *symbols):
            subscribed.extend(symbols)

        def run(self):
            raise asyncio.CancelledError

        def stop(self):
            pass

    provider = AlpacaProvider("k", "s", "sip", client=data, clock=lambda: NOW,
                              stream_factory=Stream)
    stream = provider.stream_quotes(["AAPL", "ABCD^"])
    with pytest.raises((asyncio.CancelledError, StopAsyncIteration)):
        await asyncio.wait_for(stream.__anext__(), 1)
    await stream.aclose()
    assert subscribed == ["AAPL"]


async def test_movers_combine_gainers_and_losers():
    m = lambda s: SimpleNamespace(symbol=s)
    screener = SimpleNamespace(get_market_movers=lambda req: SimpleNamespace(gainers=[m("UP")], losers=[m("DN")]))
    provider = AlpacaProvider("k", "s", "sip", client=FakeData(), clock=lambda: NOW, screener=screener)
    assert await provider.get_movers() == ["UP", "DN"]


async def test_bars_are_split_adjusted():
    data = FakeData(bars_by_feed={"sip": [_bar("SPY", NOW - timedelta(hours=2))]})
    await make(data).get_bars(["SPY"], "1Day", NOW - timedelta(days=3), NOW - timedelta(hours=1))
    assert data.bar_requests[0].adjustment.value == "split"
