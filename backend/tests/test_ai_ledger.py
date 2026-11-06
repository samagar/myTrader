from datetime import datetime, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine

from mytrader.ai.ledger import AiLedger
from mytrader.config import Settings

NY = ZoneInfo("America/New_York")


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 11, 4, 12, 0, tzinfo=NY)  # a Wednesday

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)

    def set(self, dt):
        self.now = dt


PRICES = {"m1": {"input_per_mtok": "3", "output_per_mtok": "15"}}


def make_ledger(clock, budget="20", prices=PRICES):
    s = Settings(ai={"monthly_budget_usd": budget, "prices": prices})
    return AiLedger(create_engine("sqlite://"), s, clock)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def ledger(clock):
    return make_ledger(clock)


def test_cost_from_config_prices(ledger):
    assert ledger.record("lesson", "m1", 1_000_000, 0, 10) == D("3")
    assert ledger.record("lesson", "m1", 0, 1_000_000, 10) == D("15")


def test_budget_states(ledger):
    ledger.record("x", "m1", 5_000_000, 0, 1)  # $15 of $20
    assert ledger.can_spend() == "ok"
    ledger.record("x", "m1", 500_000, 0, 1)  # $16.50 of $20
    assert ledger.can_spend() == "warn"
    ledger.record("x", "m1", 1_200_000, 0, 1)  # $20.10 of $20
    assert ledger.can_spend() == "paused"


def test_zero_budget_is_paused(clock):
    assert make_ledger(clock, budget="0").can_spend() == "paused"


def test_unpriced_model_records_zero_and_warns(ledger, caplog):
    assert ledger.record("x", "unknown", 100, 100, 1) == D("0")
    assert "unknown" in caplog.text


def test_cost_roundtrips_exactly(ledger):
    ledger.record("x", "m1", 1, 0, 1)  # 3/1e6
    assert ledger.totals().month == D("0.000003")


def test_totals_periods_in_new_york_time(clock):
    ledger = make_ledger(clock)
    one = lambda: ledger.record("f", "m1", 1_000_000, 0, 1)  # $3

    clock.set(datetime(2026, 10, 31, 23, 0, tzinfo=NY))  # previous month, Saturday
    one()
    clock.set(datetime(2026, 11, 1, 0, 30, tzinfo=NY))  # Sunday: this month, previous week
    one()
    clock.set(datetime(2026, 11, 2, 0, 5, tzinfo=NY))  # Monday: week starts here
    one()
    clock.set(datetime(2026, 11, 4, 0, 5, tzinfo=NY))  # Wednesday = today
    ledger.record("g", "m1", 0, 1_000_000, 1)  # $15
    clock.set(datetime(2026, 11, 4, 15, 0, tzinfo=NY))
    t = ledger.totals()
    assert t.today == D("15")
    assert t.week == D("18")
    assert t.month == D("21")
    assert t.by_feature == {"f": D("6"), "g": D("15")}
    assert t.by_model == {"m1": D("21")}
    assert t.budget_usd == D("20")
    assert t.budget_used_pct == D("105")


def test_week_can_start_in_previous_month(clock):
    ledger = make_ledger(clock)
    clock.set(datetime(2026, 10, 29, 12, 0, tzinfo=NY))  # Thursday
    ledger.record("f", "m1", 1_000_000, 0, 1)
    clock.set(datetime(2026, 11, 3, 12, 0, tzinfo=NY))  # next Tuesday: different week
    assert ledger.totals().week == D("0")
    clock.set(datetime(2026, 10, 30, 12, 0, tzinfo=NY))  # Friday of the same week
    assert ledger.totals().week == D("3")
    assert ledger.totals().today == D("0")
