from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine

from mytrader.engine.news import classify
from mytrader.engine.technicals import analyze
from mytrader.engine.watchlist import Watchlist
from mytrader.models import Bar


def bars(closes):
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [Bar("X", t0 + timedelta(days=i), Decimal(str(c)), Decimal(str(c * 1.01)), Decimal(str(c * 0.99)),
                Decimal(str(c)), 1000) for i, c in enumerate(closes)]


def test_uptrend_leans_bullish_and_reads_50_day():
    t = analyze("X", bars([100 + i for i in range(80)]))
    assert t is not None and t.tilt > 0
    names = {r.name: r for r in t.readings}
    assert names["50-day average"].stance == "bull"
    assert "Bollinger (20,2)" in names and "RSI (14)" in names and "MACD (12,26,9)" in names


def test_downtrend_leans_bearish():
    t = analyze("X", bars([200 - i for i in range(80)]))
    assert t is not None and t.tilt < 0


def test_too_little_history_is_none():
    assert analyze("X", bars([100] * 10)) is None


@pytest.mark.parametrize("title,lean", [
    ("Oppenheimer Raises Price Target on BILL to $60", "bullish"),
    ("JP Morgan Downgrade of Allient", "bearish"),
    ("Company announces conference attendance", "neutral"),
])
def test_headline_lean(title, lean):
    assert classify(title)[1] == lean


def test_watchlist_add_cleans_and_rejects():
    w = Watchlist(create_engine("sqlite://"))
    assert w.add(" aapl ") == "AAPL"
    w.add("AAPL")
    assert w.symbols() == ["AAPL"]
    with pytest.raises(ValueError):
        w.add("not a ticker!")
    w.remove("aapl")
    assert w.symbols() == []


def _tech(closes):
    from mytrader.engine.technicals import analyze
    return analyze("X", bars(closes))


def test_indicative_plan_for_a_buy_has_stop_below_and_target_at_twice_the_risk():
    from mytrader.engine.morning import indicative_plan
    t = _tech([100 + i * 0.5 for i in range(80)])
    plan = indicative_plan("buy", "day", t)
    assert plan["stop"] < plan["entry"] < plan["target"]
    assert plan["target"] - plan["entry"] == pytest.approx((plan["entry"] - plan["stop"]) * 2, abs=Decimal("0.02"))


def test_indicative_plan_for_a_short_mirrors_and_watch_has_none():
    from mytrader.engine.morning import indicative_plan
    t = _tech([200 - i * 0.5 for i in range(80)])
    plan = indicative_plan("short", "swing", t)
    assert plan["target"] < plan["entry"] < plan["stop"]
    assert indicative_plan("watch", "day", t) is None
