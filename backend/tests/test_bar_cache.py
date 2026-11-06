"""Bar cache tests. A fake provider stands in for Alpaca; no network."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.engine.bar_cache import BarCache
from mytrader.models import Bar

NOW = datetime(2026, 11, 5, 21, 0, tzinfo=timezone.utc)  # 16:00 New York, session just closed
START = datetime(2026, 10, 1, tzinfo=timezone.utc)


def _bar(sym, ts, close="142.1234"):
    return Bar(sym, ts, D("141.5"), D("143.25"), D("140.75"), D(close), 1000)


class FakeBars:
    """Daily bars at 05:00 UTC for each calendar day in range (weekends included; no matter)."""

    def __init__(self, missing=()):
        self.calls: list[tuple[list[str], str, datetime, datetime]] = []
        self.missing = set(missing)

    async def get_bars(self, symbols, timeframe, start, end):
        self.calls.append((list(symbols), timeframe, start, end))
        out = {}
        for s in symbols:
            if s in self.missing:
                continue
            day = start.replace(hour=5, minute=0, second=0, microsecond=0)
            if day < start:
                day += timedelta(days=1)
            bars = []
            while day <= end:
                bars.append(_bar(s, day))
                day += timedelta(days=1)
            if bars:
                out[s] = bars
        return out


@pytest.fixture
def provider():
    return FakeBars()


@pytest.fixture
def cache(tmp_path, provider):
    return BarCache(tmp_path / "bars", provider, clock=lambda: NOW)


async def test_cache_fetches_only_missing_range(cache, provider):
    end = datetime(2026, 11, 3, tzinfo=timezone.utc)
    first = await cache.get(["AAPL"], "1Day", START, end)
    assert len(provider.calls) == 1
    again = await cache.get(["AAPL"], "1Day", START, end)
    assert len(provider.calls) == 1  # second call makes 0 provider calls
    assert again == first
    # extending the end fetches only the new part
    await cache.get(["AAPL"], "1Day", START, datetime(2026, 11, 4, tzinfo=timezone.utc))
    assert len(provider.calls) == 2
    assert provider.calls[1][2] == end
    # extending the start fetches only the earlier part
    early = datetime(2026, 9, 20, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", early, end)
    assert provider.calls[2][2:] == (early, START)


async def test_cached_prices_stay_exact(cache):
    end = datetime(2026, 10, 5, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", START, end)
    bars = (await cache.get(["AAPL"], "1Day", START, end))["AAPL"]
    assert bars[0].close == D("142.1234")
    assert isinstance(bars[0].close, D) and bars[0].volume == 1000
    assert bars[0].ts.tzinfo is not None and bars[0].ts == datetime(2026, 10, 1, 5, tzinfo=timezone.utc)


async def test_files_live_under_timeframe_and_symbol(tmp_path, provider):
    cache = BarCache(tmp_path / "bars", provider, clock=lambda: NOW)
    await cache.get(["AAPL"], "1Day", START, datetime(2026, 10, 3, tzinfo=timezone.utc))
    assert (tmp_path / "bars" / "1Day" / "AAPL.parquet").is_file()
    assert not list((tmp_path / "bars" / "1Day").glob("*.tmp*"))


async def test_current_session_and_last_16_minutes_are_never_written(tmp_path):
    now = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)  # 10:00 New York, mid-session
    provider = FakeBars()
    cache = BarCache(tmp_path, provider, clock=lambda: now)
    start = datetime(2026, 11, 3, tzinfo=timezone.utc)
    first = await cache.get(["AAPL"], "1Day", start, now)
    assert first["AAPL"][-1].ts == datetime(2026, 11, 5, 5, tzinfo=timezone.utc)  # today's, fresh
    on_disk = BarCache(tmp_path, FakeBars(), clock=lambda: now)._read("AAPL", "1Day")
    assert on_disk is not None and max(b.ts for b in on_disk.bars) < datetime(
        2026, 11, 5, tzinfo=timezone.utc
    )
    await cache.get(["AAPL"], "1Day", start, now)
    assert len(provider.calls) == 2  # the unfinished tail was fetched again


async def test_partial_bar_does_not_stick(tmp_path):
    """Intraday: a bar from 5 minutes ago is fetched fresh next time, even after the session."""
    clock = {"now": datetime(2026, 11, 5, 20, 55, tzinfo=timezone.utc)}  # 15:55 New York
    provider = FakeBars()
    cache = BarCache(tmp_path, provider, clock=lambda: clock["now"])
    start = datetime(2026, 11, 5, 14, 0, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Min", start, clock["now"])
    stored = cache._read("AAPL", "1Min")
    assert stored is None or all(
        b.ts <= clock["now"] - timedelta(minutes=16) for b in stored.bars
    )


async def test_data_older_than_16_minutes_after_the_close_is_cached(tmp_path):
    now = datetime(2026, 11, 5, 22, 0, tzinfo=timezone.utc)  # 17:00 New York
    provider = FakeBars()
    cache = BarCache(tmp_path, provider, clock=lambda: now)
    start, end = datetime(2026, 11, 3, tzinfo=timezone.utc), datetime(2026, 11, 5, 6, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", start, end)
    await cache.get(["AAPL"], "1Day", start, end)
    assert len(provider.calls) == 1


async def test_corrupt_file_is_a_miss_and_is_refetched(cache, provider, tmp_path):
    end = datetime(2026, 10, 5, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", START, end)
    path = tmp_path / "bars" / "1Day" / "AAPL.parquet"
    path.write_bytes(b"not a parquet file")
    bars = await cache.get(["AAPL"], "1Day", START, end)
    assert len(provider.calls) == 2 and len(bars["AAPL"]) == 4
    await cache.get(["AAPL"], "1Day", START, end)
    assert len(provider.calls) == 2  # repaired


async def test_write_is_atomic_failed_write_leaves_old_file(cache, provider, tmp_path, monkeypatch):
    end = datetime(2026, 10, 5, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", START, end)
    path = tmp_path / "bars" / "1Day" / "AAPL.parquet"
    before = path.read_bytes()
    import pyarrow.parquet as pq

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(pq, "write_table", boom)
    with pytest.raises(OSError):
        await cache.get(["AAPL"], "1Day", START, datetime(2026, 10, 9, tzinfo=timezone.utc))
    assert path.read_bytes() == before
    assert [p.name for p in path.parent.iterdir()] == ["AAPL.parquet"]


async def test_many_symbols_batch_in_chunks_of_100(cache, provider):
    symbols = [f"S{i}" for i in range(250)]
    out = await cache.get(symbols, "1Day", START, datetime(2026, 10, 2, tzinfo=timezone.utc))
    assert [len(c[0]) for c in provider.calls] == [100, 100, 50]
    assert set(out) == set(symbols)


async def test_symbol_with_no_bars_is_absent_not_an_error(tmp_path):
    provider = FakeBars(missing={"ZZZZ"})
    cache = BarCache(tmp_path, provider, clock=lambda: NOW)
    out = await cache.get(["AAPL", "ZZZZ"], "1Day", START, datetime(2026, 10, 3, tzinfo=timezone.utc))
    assert "ZZZZ" not in out and "AAPL" in out
    assert not (tmp_path / "1Day" / "ZZZZ.parquet").exists()


async def test_only_missing_symbols_are_fetched(cache, provider):
    end = datetime(2026, 10, 3, tzinfo=timezone.utc)
    await cache.get(["AAPL"], "1Day", START, end)
    await cache.get(["AAPL", "MSFT"], "1Day", START, end)
    assert provider.calls[1][0] == ["MSFT"]


async def test_unsafe_symbol_is_not_used_as_a_path(cache, provider, tmp_path):
    out = await cache.get(["../evil"], "1Day", START, datetime(2026, 10, 3, tzinfo=timezone.utc))
    assert "../evil" in out
    assert not (tmp_path / "evil.parquet").exists()
    assert not list(tmp_path.rglob("evil*"))


def test_default_root_is_under_repo_not_cwd():
    from mytrader.engine.bar_cache import default_root
    from mytrader.config import REPO_ROOT

    assert default_root() == REPO_ROOT / "data" / "bars"


class FixedBars:
    """Serves a fixed list of bars within [start, end]."""

    def __init__(self, stamps):
        self.stamps = stamps
        self.calls = []

    async def get_bars(self, symbols, timeframe, start, end):
        self.calls.append((list(symbols), start, end))
        return {s: [_bar(s, t) for t in self.stamps if start <= t <= end] for s in symbols}


def _utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


async def test_request_ending_before_cov_start_keeps_coverage_honest(cache, provider):
    await cache.get(["AAPL"], "1Day", START, _utc(2026, 10, 5))  # file covers Oct 1 .. Oct 5
    early = await cache.get(["AAPL"], "1Day", _utc(2026, 9, 1), _utc(2026, 9, 10, 5))
    assert early["AAPL"][-1].ts == _utc(2026, 9, 10, 5)
    n = len(provider.calls)
    mid = await cache.get(["AAPL"], "1Day", _utc(2026, 9, 20), _utc(2026, 9, 22, 6))
    assert [b.ts.day for b in mid["AAPL"]] == [20, 21, 22]  # not silently empty
    assert len(provider.calls) == n  # the gap was fetched and stored, so this is a hit
    stored = cache._read("AAPL", "1Day")
    days = {b.ts for b in stored.bars}
    assert all(
        _utc(2026, 9, 1, 5) + timedelta(days=i) in days for i in range(0, 34)
    )  # every day in the claimed range is really there


@pytest.mark.parametrize("tf,now,stamps,expected_last", [
    # 16:05 New York: the daily bar for today is not final until the close + 16 minutes
    ("1Day", _utc(2026, 11, 5, 21, 5), [_utc(2026, 11, 4, 5), _utc(2026, 11, 5, 5)], _utc(2026, 11, 4, 5)),
    # 16:05 NY: the 15:00 hourly bar ends at 16:00, past what SIP has (~15:49); 14:00 is final
    ("1Hour", _utc(2026, 11, 5, 21, 5), [_utc(2026, 11, 5, 19), _utc(2026, 11, 5, 20)], _utc(2026, 11, 5, 19)),
    # half day (Fri 2026-11-27 closes 13:00 NY): at 13:10 the session is not safe yet
    ("1Day", _utc(2026, 11, 27, 18, 10), [_utc(2026, 11, 27, 5)], None),
    # at 13:20 it is
    ("1Day", _utc(2026, 11, 27, 18, 20), [_utc(2026, 11, 27, 5)], _utc(2026, 11, 27, 5)),
])
async def test_only_bars_whose_end_is_past_the_sip_lag_are_stored(tmp_path, tf, now, stamps, expected_last):
    provider = FixedBars(stamps)
    cache = BarCache(tmp_path, provider, clock=lambda: now)
    out = await cache.get(["AAPL"], tf, _utc(2026, 11, 1), now)
    assert [b.ts for b in out["AAPL"]] == stamps  # fresh data is still returned
    stored = cache._read("AAPL", tf)
    last = max((b.ts for b in stored.bars), default=None) if stored else None
    assert last == expected_last
    await cache.get(["AAPL"], tf, _utc(2026, 11, 1), now)
    # an unfinished tail is fetched again; a finished one is a hit
    assert len(provider.calls) == (1 if expected_last == stamps[-1] else 2)


async def test_bar_exactly_at_end_is_returned_the_same_on_repeat(tmp_path):
    stamps = [_utc(2026, 10, d, 5) for d in (1, 2, 3)]
    provider = FixedBars(stamps)
    cache = BarCache(tmp_path, provider, clock=lambda: NOW)
    end = _utc(2026, 10, 3, 5)  # aligned to the last bar
    first = await cache.get(["AAPL"], "1Day", START, end)
    second = await cache.get(["AAPL"], "1Day", START, end)
    assert first == second and first["AAPL"][-1].ts == end
    assert len(provider.calls) == 1
