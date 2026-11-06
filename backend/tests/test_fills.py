from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.config import Settings
from mytrader.db import Base, make_engine
from mytrader.engine.fills import Fill, match_fills, off_plan
from mytrader.engine.risk import RiskPlan
from mytrader.engine.score import Check, Scored
from mytrader.engine.setups import Trigger
from mytrader.engine.signals import SignalStore

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


def signal(id=1, symbol="AAA", side="long", resolved=None, entry_low="100", entry_high="100.5"):
    return SimpleNamespace(id=id, symbol=symbol, side=side, created_at=NOW, resolved_at=resolved,
                           entry_low=D(entry_low), entry_high=D(entry_high))


def fill(symbol="AAA", side="buy", qty="10", price="100.5", minutes=1):
    return Fill("A1", symbol, side, D(qty), D(price), NOW + timedelta(minutes=minutes))


def test_fill_matches_by_symbol_side_and_window():
    [m] = match_fills([signal()], [fill()])
    assert m.signal_id == 1 and m.qty == D(10) and m.avg_price == D("100.5")


def test_fill_outside_window_is_off_plan():
    resolved = NOW + timedelta(minutes=5)
    fills = [fill(minutes=6)]
    assert match_fills([signal(resolved=resolved)], fills) == []
    assert off_plan(fills, []) == fills


def test_fill_before_the_signal_is_off_plan():
    assert match_fills([signal()], [fill(minutes=-1)]) == []


def test_other_symbol_or_wrong_side_is_off_plan():
    assert match_fills([signal()], [fill(symbol="ZZZ"), fill(side="sell")]) == []


def test_partial_fills_average_into_one_match():
    [m] = match_fills([signal()], [fill(qty="10", price="100"), fill(qty="30", price="101", minutes=2)])
    assert m.qty == D(40) and m.avg_price == D("100.75") and len(m.fills) == 2


def test_short_entry_matches_a_sell():
    [m] = match_fills([signal(side="short")], [fill(side="sell", price="99.8")])
    assert m.qty == D(10)


def test_slippage_is_against_the_worst_entry():
    [m] = match_fills([signal()], [fill(price="101.505")])
    assert m.slippage_pct == D("1")  # paid 1% over 100.5
    [s] = match_fills([signal(side="short")], [fill(side="sell", price="99")])
    assert s.slippage_pct == D("1")  # sold 1% under 100


def test_off_plan_excludes_matched_fills():
    f, other = fill(), fill(symbol="ZZZ")
    assert off_plan([f, other], match_fills([signal()], [f])) == [other]


def test_paper_mode_defaults_on():
    assert Settings().signals.paper_mode is True


@pytest.fixture
def store(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return SignalStore(e, lambda: NOW)


def add(store, symbol="AAA"):
    plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 10, D("15"), NOW + timedelta(minutes=15), D("101"), [])
    return store.add(symbol, Trigger("orb_long", "intraday", "long", D(100), D(99), ["r"]), plan, Scored(86, [Check(True, "ok")]), True)


def test_set_action_marks_a_signal_taken(store):
    s = add(store)
    assert store.set_action(s.id, "taken").action == "taken"
    assert [x.id for x in store.taken_today()] == [s.id]


def test_action_on_an_ended_signal_is_refused(store):
    s = add(store)
    store.expire(NOW + timedelta(minutes=16))
    assert store.set_action(s.id, "taken") is None


def test_action_on_a_missing_signal_is_refused(store):
    assert store.set_action(99, "taken") is None


def test_engine_and_you_records_differ(store):
    a, b = add(store, "A"), add(store, "B")
    store.set_action(a.id, "taken")
    for symbol in ("A", "B"):
        store.resolve_tick(symbol, D("100.2"), NOW + timedelta(minutes=1))
    store.resolve_tick("A", D("103"), NOW + timedelta(minutes=2))
    store.resolve_tick("B", D("99"), NOW + timedelta(minutes=2))
    assert store.record().trades == 2
    you = store.record(action="taken")
    assert you.trades == 1 and you.win_rate == D(1)
