import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.engine.engine import SignalEngine
from mytrader.models import Bar

NOW = datetime(2026, 11, 17, 20, 0, tzinfo=timezone.utc)  # Tuesday afternoon, New York


def bars(days, per_day=3):
    out = []
    for d in days:
        start = datetime(2026, 11, d, 14, 30, tzinfo=timezone.utc)
        out += [Bar("X", start + timedelta(minutes=5 * i), D(1), D(2), D(1), D(2), 10) for i in range(per_day)]
    return out


def engine(minute_bars, daily_bars=None):
    seen = {}

    async def intraday(symbols, frame, start, end):
        seen["frame"] = frame
        return {"X": minute_bars}

    async def daily(symbols, frame, start, end):
        seen["frame"] = frame
        return {"X": daily_bars or []}

    e = SignalEngine.__new__(SignalEngine)
    e._intraday, e._daily = intraday, daily
    return e, seen


def test_one_day_is_the_latest_session_in_five_minute_bars():
    e, seen = engine(bars([13, 16, 17]))
    got = asyncio.run(e.chart_candles("X", "1D", NOW))
    assert seen["frame"] == "5Min" and len(got) == 3
    assert {b.ts.day for b in got} == {17}


def test_five_days_keeps_the_last_five_sessions_in_fifteen_minute_bars():
    e, seen = engine(bars([9, 10, 11, 12, 13, 16, 17]))
    got = asyncio.run(e.chart_candles("X", "5D", NOW))
    assert seen["frame"] == "15Min"
    assert sorted({b.ts.day for b in got}) == [11, 12, 13, 16, 17]


def test_a_month_or_more_is_daily():
    e, seen = engine([], bars([16, 17], per_day=1))
    got = asyncio.run(e.chart_candles("X", "6M", NOW))
    assert seen["frame"] == "1Day" and len(got) == 2
