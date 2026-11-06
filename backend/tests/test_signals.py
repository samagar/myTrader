from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.risk import RiskPlan
from mytrader.engine.score import Check, Scored
from mytrader.engine.setups import Trigger
from mytrader.engine.signals import SignalStore
from mytrader.models import Bar

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)  # 10:00 ET
CLOSE = datetime(2026, 11, 5, 21, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def engine(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return e


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(engine, clock):
    return SignalStore(engine, clock)


def trig(symbol_side="long", style="intraday", setup=None):
    return Trigger(setup or f"orb_{symbol_side}", style, symbol_side, D(100), D(99), ["r"])


LONG_PLAN = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"),
                     NOW + timedelta(minutes=15), D("101"), ["w"])
SHORT_PLAN = RiskPlan(D("99.5"), D("100"), D("101"), D("97"), D("2"), 10, D("15"),
                      NOW + timedelta(minutes=15), D("99"), ["w"])
SCORED = Scored(86, [Check(True, "ok")])


def add_long(store, symbol="AAA", paper=True, style="intraday", plan=LONG_PLAN):
    return store.add(symbol, trig(style=style), plan, SCORED, paper=paper)


def add_short(store):
    return store.add("BBB", trig("short"), SHORT_PLAN, SCORED, paper=True)


def get(store, signal):
    return next(s for s in store.today() if s.id == signal.id)


def test_add_keeps_the_whole_plan(store):
    s = add_long(store)
    assert (s.symbol, s.setup, s.side, s.state, s.score) == ("AAA", "orb_long", "long", "open", 86)
    assert s.entry_high == D("100.5") and s.warnings == ["w"]
    assert s.checklist == [{"ok": True, "text": "ok"}]


def test_same_symbol_setup_day_is_not_duplicated(store):
    assert add_long(store) is not None
    assert add_long(store) is None


def test_other_symbol_or_setup_is_not_a_duplicate(store):
    add_long(store)
    assert add_long(store, symbol="ZZZ") is not None
    assert store.add("AAA", trig(setup="vwap_reclaim_long"), LONG_PLAN, SCORED, paper=True) is not None


def test_next_day_is_not_a_duplicate(store, clock):
    add_long(store)
    clock.now += timedelta(days=1)
    assert add_long(store) is not None


def test_duplicate_survives_restart(store, engine, clock):
    add_long(store)
    assert add_long(SignalStore(engine, clock)) is None


def test_open_signals_resolve_after_restart(store, engine, clock):
    s = add_long(store)
    again = SignalStore(engine, clock)
    again.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    again.resolve_tick("AAA", D("103"), NOW + timedelta(minutes=2))
    assert get(again, s).state == "target"


def test_expires_at_valid_until_when_untouched(store, clock):
    s = add_long(store)
    clock.now = NOW + timedelta(minutes=16)
    store.expire(clock.now)
    assert get(store, s).state == "expired"


def test_touched_signal_outlives_valid_until(store, clock):
    s = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    store.expire(NOW + timedelta(minutes=16))
    assert get(store, s).state == "open"


def test_price_running_past_zone_expires(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("101"), NOW + timedelta(minutes=1))
    assert get(store, s).state == "expired"


def test_short_running_past_zone_expires(store):
    s = add_short(store)
    store.resolve_tick("BBB", D("99"), NOW + timedelta(minutes=1))
    assert get(store, s).state == "expired"


def test_long_hits_target(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    store.resolve_tick("AAA", D("103"), NOW + timedelta(minutes=2))
    got = get(store, s)
    fill, out = D("100.5") * D("1.0005"), D("103") * D("0.9995")
    assert got.state == "target" and got.exit_price == D("103") and got.r_multiple == (out - fill) / D("1.5")


def test_short_hits_stop_on_a_rise(store):
    s = add_short(store)
    store.resolve_tick("BBB", D("99.8"), NOW + timedelta(minutes=1))
    store.resolve_tick("BBB", D("101"), NOW + timedelta(minutes=2))
    got = get(store, s)
    assert got.state == "stop" and D("-1.2") < got.r_multiple < D("-1")  # slippage costs a little more


def test_bar_touching_stop_and_target_is_a_stop(store):
    s = add_long(store)
    store.resolve_bar(Bar("AAA", NOW, D("100.2"), D("103.5"), D("98.5"), D("101"), 10))
    assert get(store, s).state == "stop"


def test_other_symbols_are_untouched(store):
    s = add_long(store)
    store.resolve_tick("ZZZ", D("200"), NOW + timedelta(minutes=1))
    assert get(store, s).state == "open"


def test_intraday_times_out_at_the_close(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    store.resolve_tick("AAA", D("101"), NOW + timedelta(minutes=2))
    store.expire(CLOSE)
    got = get(store, s)
    assert got.state == "timeout" and got.exit_price == D("101")


def test_intraday_times_out_at_a_half_day_close(engine):
    half = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)
    store = SignalStore(engine, Clock(half))
    plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"),
                    half + timedelta(minutes=15), D("101"), [])
    s = add_long(store, plan=plan)
    store.resolve_tick("AAA", D("100.2"), half + timedelta(minutes=1))
    store.expire(datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc))
    assert store.open() == [] and s.id


def test_swing_times_out_after_5_sessions(store, clock):
    plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"),
                    NOW + timedelta(days=1), D("101"), [])
    s = add_long(store, style="swing", plan=plan)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(hours=20))
    store.expire(datetime(2026, 11, 11, 21, 0, tzinfo=timezone.utc))  # 4 sessions later
    assert store.open()[0].id == s.id
    store.expire(datetime(2026, 11, 12, 21, 0, tzinfo=timezone.utc))
    assert store.open() == []


def test_last_price_is_kept_for_a_timeout(store):
    s = add_long(store)
    store.resolve_bar(Bar("AAA", NOW, D("100.2"), D("100.3"), D("100.1"), D("100.2"), 10))
    got = get(store, s)
    assert got.last_price == D("100.2")


def test_expired_never_counts_in_record(store, clock):
    add_long(store)
    store.expire(NOW + timedelta(minutes=16))
    assert store.record().trades == 0


def test_record_filters_and_limits(store):
    a = add_long(store)
    b = add_short(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    store.resolve_tick("AAA", D("103"), NOW + timedelta(minutes=2))
    store.resolve_tick("BBB", D("99.8"), NOW + timedelta(minutes=3))
    store.resolve_tick("BBB", D("101"), NOW + timedelta(minutes=4))
    assert store.record().trades == 2
    assert store.record(side="short").trades == 1
    assert store.record(setup="orb_long").win_rate == D(1)
    assert store.record(last=1).trades == 1 and store.record(last=1).expectancy_r < D(-1)
    assert a.id != b.id


def test_paper_flag_stored_from_settings(store):
    assert add_long(store, paper=True).paper is True
    assert add_long(store, symbol="ZZZ", paper=False).paper is False


def test_today_keeps_yesterdays_open_swing(store, clock):
    plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"),
                    NOW + timedelta(days=1), D("101"), [])
    s = add_long(store, style="swing", plan=plan)
    clock.now += timedelta(days=1)
    assert [x.id for x in store.today()] == [s.id]


def test_a_bar_from_before_a_signal_cannot_touch_it(store):
    s = add_long(store)
    earlier = Bar("AAA", NOW - timedelta(minutes=30), D("100.2"), D("100.3"), D("98"), D("99"), 10)
    store.resolve_bar(earlier)
    got = get(store, s)
    assert got.state == "open" and got.touched_at is None


def test_two_signals_on_one_symbol_keep_their_own_timelines(store, clock):
    first = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    clock.now = NOW + timedelta(minutes=31)
    late_plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"),
                         clock.now + timedelta(minutes=15), D("101"), [])
    second = store.add("AAA", trig(setup="vwap_reclaim_long"), late_plan, SCORED, paper=True)
    store.resolve_bar(Bar("AAA", NOW + timedelta(minutes=10), D("100.2"), D("100.3"), D("98"), D("99"), 10))
    assert get(store, first).state == "stop"
    assert get(store, second).state == "open" and get(store, second).touched_at is None


def test_a_bar_before_entry_cannot_stop_a_touched_signal(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=5))
    store.resolve_bar(Bar("AAA", NOW + timedelta(minutes=1), D("100.2"), D("100.3"), D("98"), D("99"), 10))
    assert get(store, s).state == "open"


def test_a_gap_through_the_stop_records_the_real_loss(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("100.2"), NOW + timedelta(minutes=1))
    store.resolve_bar(Bar("AAA", NOW + timedelta(minutes=2), D("95"), D("95"), D("94"), D("94.5"), 10))
    got = get(store, s)
    assert got.exit_price == D("95") and got.r_multiple < D(-3)


def test_price_falling_past_the_stop_before_entry_ends_it(store):
    s = add_long(store)
    store.resolve_tick("AAA", D("98"), NOW + timedelta(minutes=1))
    assert get(store, s).state == "expired"
