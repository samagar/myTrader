"""A whole session through the real engine, store and API views, with fake market data."""
from datetime import timedelta
from decimal import Decimal as D

from mytrader.models import Bar
from tests.test_engine import GOOD, SCAN, Feed, allow, build, db  # noqa: F401 - db is a fixture


async def test_signal_is_created_resolved_and_recorded_with_no_duplicate_after_restart(db):  # noqa: F811
    allow(db, GOOD)
    engine = build(db)
    [signal] = await engine.scan(SCAN)
    assert signal.state == "open"

    # the app restarts mid-session: nothing repeats, and the open signal carries on
    restarted = build(db)
    assert await restarted.scan(SCAN + timedelta(seconds=30)) == []

    later = SCAN + timedelta(minutes=5)
    touch = Bar("AAA", later, D("101.6"), D("101.7"), D("101.5"), D("101.6"), 100)
    win = Bar("AAA", later + timedelta(minutes=1), D("105"), D("120"), D("104"), D("118"), 100)
    restarted.resolve_bars({"AAA": [touch, win]})

    [done] = restarted._store.today()
    assert done.state == "target" and done.r_multiple > 0
    record = restarted._store.record()
    assert record.trades == 1 and record.win_rate == D(1)
    assert restarted._store.record(setup=GOOD).expectancy_r > 0
