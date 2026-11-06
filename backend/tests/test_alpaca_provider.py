"""Alpaca provider tests. Synthetic data only; Alpaca is never called and no keys are read."""
import asyncio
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


def _snap(price, prior):
    return SimpleNamespace(
        latest_trade=SimpleNamespace(price=price, timestamp=NOW),
        previous_daily_bar=SimpleNamespace(close=prior),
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
