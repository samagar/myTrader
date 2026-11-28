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


def _bars_v(closes, vols=None, wide=0.03):
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    vols = vols or [1000] * len(closes)
    return [Bar("X", t0 + timedelta(days=i), Decimal(str(c)), Decimal(str(c * (1 + wide))),
                Decimal(str(c * (1 - wide))), Decimal(str(c)), v) for i, (c, v) in enumerate(zip(closes, vols))]


def _tech_v(closes, vols=None, wide=0.03):
    from mytrader.engine.technicals import analyze
    return analyze("X", _bars_v(closes, vols, wide))


def test_technicals_report_relative_volume_and_rsi():
    t = _tech_v([100 + i for i in range(60)], [1000] * 59 + [3000])
    assert t.rel_volume == Decimal("3.0") and t.rsi is not None


def test_oversold_long_downtrend_becomes_a_bounce_short_with_entry_above_the_close():
    from mytrader.engine.morning import _entry, is_bounce_short
    closes = [200 - i * 1.2 for i in range(90)]
    t = _tech_v(closes)
    assert is_bounce_short(t)
    e = _entry(t, [], True, "scan")
    assert (e["side"], e["setup"], e["style"]) == ("short", "bounce_short", "swing")
    assert e["plan"]["entry"] > t.close and e["plan"]["target"] < t.close < e["plan"]["stop"]
    assert "Wait for a bounce" in e["why"][0]


def test_bounce_short_is_skipped_when_the_stock_cannot_be_shorted():
    from mytrader.engine.morning import _entry
    e = _entry(_tech_v([200 - i * 1.2 for i in range(90)]), [], False, "scan")
    assert e["setup"] != "bounce_short"


def test_an_uptrend_is_not_a_bounce_short():
    from mytrader.engine.morning import is_bounce_short
    assert not is_bounce_short(_tech_v([100 + i for i in range(90)]))


def test_day_entry_needs_room_attention_and_direction():
    from mytrader.engine.morning import day_entry
    busy = _tech_v([100 + (i % 2) * 4 for i in range(80)], [1000] * 79 + [3000], wide=0.04)
    e = day_entry(busy, [], True, Decimal("2.5"))
    assert e and e["style"] == "day" and e["side"] == "buy" and e["gap_pct"] == Decimal("2.5")
    assert e["plan"]["stop"] < e["plan"]["entry"] < e["plan"]["target"]
    assert day_entry(busy, [], True, Decimal("-2.5"))["side"] == "short"
    assert day_entry(busy, [], False, Decimal("-2.5")) is None  # not shortable
    quiet = _tech_v([100 + (i % 2) * 0.2 for i in range(80)], wide=0.004)
    assert day_entry(quiet, [], True, Decimal("3")) is None  # no room to move


def test_deal_mixes_kinds_and_does_not_repeat_a_symbol():
    from mytrader.engine.morning import deal
    mk = lambda s: {"symbol": s}  # noqa: E731
    out = deal({"swing": [mk("A"), mk("B"), mk("C")], "day": [mk("D"), mk("A")], "bounce": [mk("E")]})
    assert [p["symbol"] for p in out][:4] == ["A", "D", "B", "E"]
    assert sorted(p["symbol"] for p in out) == ["A", "B", "C", "D", "E"]
