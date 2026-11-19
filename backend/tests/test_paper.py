from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.models import Bar
from mytrader.portfolio.paper import PaperBook

OPEN = datetime(2026, 11, 9, 15, 0, tzinfo=timezone.utc)  # 10:00 New York
now = {"t": OPEN}


@pytest.fixture
def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    now["t"] = OPEN
    return PaperBook(e, lambda: now["t"], lambda: D("0.5"))


def bar(minute, o, h, l, c):
    return Bar("X", OPEN + timedelta(minutes=minute), D(o), D(h), D(l), D(c), 1000)


def test_a_fill_risks_a_fixed_share_of_the_account(book):
    t = book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    assert t["qty"] == 100  # 0.5% of 20,000 is $100 of risk, $1 a share
    assert t["risk_usd"] == D("100.00")


def test_cash_limits_the_size(book):
    t = book.open_trade("X", "long", "day", D("500"), D("499.9"), D("500.4"), "morning")
    assert t["qty"] == 40  # 20,000 / 500, not the 1000 the tiny stop would allow


def test_refuses_a_plan_the_price_has_already_passed(book):
    with pytest.raises(ValueError, match="already past"):
        book.open_trade("X", "long", "day", D("48"), D("49"), D("52"), "morning")
    with pytest.raises(ValueError, match="already open|already have"):
        book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
        book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")


def test_target_ends_a_long_and_the_account_grows(book):
    book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    now["t"] = OPEN + timedelta(minutes=30)
    book.resolve({"X": [bar(1, "50", "50.5", "49.8", "50.2"), bar(2, "50.2", "52.1", "50.1", "52")]})
    v = book.view({})
    assert v["closed"][0]["state"] == "target" and v["closed"][0]["pnl"] == D("200.00")
    assert v["equity"] == D("20200.00") and v["stats"]["expectancy_r"] == D("2.00")


def test_stop_wins_when_one_bar_touches_both(book):
    book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    book.resolve({"X": [bar(1, "50", "52.5", "48.5", "50")]})
    assert book.view({})["closed"][0]["state"] == "stop"


def test_short_profits_when_price_falls_and_unrealized_shows_live(book):
    book.open_trade("X", "short", "day", D("50"), D("51"), D("48"), "trade_now", "orb_short")
    v = book.view({"X": D("49")})
    assert v["open"][0]["pnl"] == D("100") and v["unrealized"] == D("100") and v["equity"] == D("20100")


def test_a_day_trade_is_closed_at_the_session_end(book):
    book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    now["t"] = datetime(2026, 11, 9, 22, 0, tzinfo=timezone.utc)  # after the 4pm close
    book.resolve({"X": [bar(1, "50", "50.5", "49.5", "50.3"), bar(200, "50.3", "50.4", "50.0", "50.1")]})
    v = book.view({})
    assert v["closed"][0]["state"] == "timeout" and v["closed"][0]["exit_price"] == D("50.1")


def test_reset_starts_over(book):
    book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    book.reset(D("30000"))
    v = book.view({})
    assert v["open"] == [] and v["equity"] == D("30000")
    with pytest.raises(ValueError):
        book.reset(D("5"))


def test_a_second_open_trade_in_the_same_stock_needs_again(book):
    book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    with pytest.raises(ValueError, match="already have an open"):
        book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning")
    second = book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning", again=True)
    assert second["qty"] > 0


def test_your_own_share_count_is_used_as_given(book):
    t = book.open_trade("X", "long", "day", D("50"), D("49"), D("52"), "morning", qty=7)
    assert t["qty"] == 7 and t["risk_usd"] == D("7.00")


def test_your_own_share_count_is_refused_not_shrunk_when_cash_is_short(book):
    with pytest.raises(ValueError, match="practice cash"):
        book.open_trade("X", "long", "day", D("500"), D("499"), D("502"), "morning", qty=1000)
