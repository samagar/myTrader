from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.config import Settings
from mytrader.engine.risk import plan_trade
from mytrader.engine.setups import MarketContext, Trigger
from mytrader.models import Bar
from mytrader.providers.yahoo_facts import Facts

S = Settings()
NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)  # 10:00 ET
AFTER_CLOSE = datetime(2026, 11, 5, 22, 0, tzinfo=timezone.utc)
NO_FACTS = Facts(None, None, None)
EQUITY = D("50650")


def bar(close, low=None, day=5, minute=0):
    c = D(close)
    return Bar("X", datetime(2026, 11, day, 14, 30 + minute, tzinfo=timezone.utc), c, c, D(low) if low else c, c, 1000)


def ctx(close, atr, prior_close=None, daily=(), now=NOW, low=None):
    from mytrader.engine.indicators import DayLevels

    p = D(prior_close or close)
    return MarketContext("X", now, [bar(close, low)], list(daily), DayLevels(p, p, p), None, None, D(atr))


def trig(side="long", level="142.10", stop_ref="141.90", style="intraday"):
    return Trigger("orb_" + side, style, side, D(level), D(stop_ref), ["r"])


LONG = trig()
SHORT = trig("short", "13.50", "13.54")


def long_plan(**kw):
    return plan_trade(LONG, ctx("142.30", "5"), EQUITY, kw.pop("facts", NO_FACTS), S, **kw)


def short_plan(facts=NO_FACTS, **kw):
    return plan_trade(SHORT, ctx("13.46", "0.8"), EQUITY, facts, S, **kw)


def test_long_plan_matches_worked_example():
    p = long_plan()
    assert (p.entry_low, p.entry_high, p.stop, p.target) == (D("142.10"), D("142.60"), D("141.40"), D("145.452"))
    assert p.reward_risk.quantize(D("0.1")) == D("2.4") and p.shares == 211


def test_short_plan_measures_from_lowest_entry():
    p = short_plan()
    assert (p.entry_low, p.entry_high, p.stop, p.target) == (D("13.42"), D("13.50"), D("13.62"), D("13.02"))
    assert p.reward_risk == D("2") and p.shares == 1266


def test_target_is_at_least_two_percent_from_worst_entry():
    p = long_plan()
    assert (p.target - p.entry_high) / p.entry_high >= D("0.02")


def test_refuses_a_target_too_far_for_the_stock():
    assert plan_trade(LONG, ctx("142.30", "1"), EQUITY, NO_FACTS, S) is None


def test_swing_allows_a_longer_reach():
    t = trig(style="swing")
    daily = [bar("142.30")]
    assert plan_trade(t, ctx("142.30", "1", daily=daily, now=AFTER_CLOSE), EQUITY, NO_FACTS, S) is not None


def test_refuses_stop_on_the_wrong_side():
    assert plan_trade(trig(stop_ref="150"), ctx("142.30", "5"), EQUITY, NO_FACTS, S) is None


def test_refuses_price_at_or_under_five_dollars():
    t = trig(level="5.00", stop_ref="4.90")
    assert plan_trade(t, ctx("5.00", "0.5"), EQUITY, NO_FACTS, S) is None


def test_refuses_a_wide_spread():
    assert long_plan(spread_pct=D("0.31")) is None
    assert long_plan(spread_pct=D("0.30")) is not None


def test_refuses_when_price_already_ran_past_the_zone():
    assert plan_trade(LONG, ctx("144", "5"), EQUITY, NO_FACTS, S) is None


def test_refuses_short_under_ssr_today():
    c = ctx("13.46", "0.8", prior_close="15.00", low="13.40")
    assert plan_trade(SHORT, c, EQUITY, NO_FACTS, S) is None


def test_refuses_short_under_ssr_from_the_prior_session():
    prev = [bar("20", day=3), bar("17", low="17.90", day=4)]
    assert plan_trade(SHORT, ctx("13.46", "0.8", daily=prev), EQUITY, NO_FACTS, S) is None


def test_ssr_does_not_block_a_long():
    c = ctx("142.30", "5", prior_close="160", low="142")
    assert plan_trade(LONG, c, EQUITY, NO_FACTS, S) is not None


def test_swing_blocked_by_earnings_in_window():
    t = trig(style="swing")
    facts = Facts(None, None, date(2026, 11, 10))
    c = ctx("142.30", "5", daily=[bar("142.30")], now=AFTER_CLOSE)
    assert plan_trade(t, c, EQUITY, facts, S) is None


def test_swing_with_earnings_after_the_window_passes():
    t = trig(style="swing")
    facts = Facts(None, None, date(2026, 12, 1))
    c = ctx("142.30", "5", daily=[bar("142.30")], now=AFTER_CLOSE)
    assert plan_trade(t, c, EQUITY, facts, S) is not None


def test_unknown_float_does_not_block_or_tighten():
    assert short_plan(Facts(None, D("30"), None)).stop == D("13.62")


def test_squeeze_risk_tightens_stop_and_warns():
    p = short_plan(Facts(D("40000000"), D("19"), None))
    assert p.stop == D("13.57") and any("Squeeze" in w for w in p.warnings)


def test_squeeze_does_not_touch_a_long():
    assert long_plan(facts=Facts(D("40000000"), D("19"), None)).stop == D("141.40")


def test_every_short_warns_to_confirm_borrow():
    assert "Confirm you can borrow before entering" in short_plan().warnings


def test_every_plan_says_to_confirm_tradable():
    assert "Confirm it's tradable in Robinhood" in long_plan().warnings


def test_swing_short_warns_overnight_gap():
    t = trig("short", "13.50", "13.54", style="swing")
    c = ctx("13.46", "0.8", daily=[bar("13.46")], now=AFTER_CLOSE)
    assert any("gap" in w.lower() for w in plan_trade(t, c, EQUITY, NO_FACTS, S).warnings)


@pytest.mark.parametrize("equity", [None, D("0")])
def test_unknown_or_empty_equity_returns_none(equity):
    assert plan_trade(LONG, ctx("142.30", "5"), equity, NO_FACTS, S) is None


def test_unknown_atr_returns_none():
    c = MarketContext("X", NOW, [bar("142.30")], [], None, None, None, None)
    assert plan_trade(LONG, c, EQUITY, NO_FACTS, S) is None


def test_too_little_equity_for_one_share_returns_none():
    assert plan_trade(LONG, ctx("142.30", "5"), D("100"), NO_FACTS, S) is None


def test_intraday_valid_for_15_minutes():
    assert long_plan().valid_until == NOW + timedelta(minutes=15)


def test_intraday_valid_stops_at_the_close():
    late = datetime(2026, 11, 5, 20, 55, tzinfo=timezone.utc)
    c = ctx("142.30", "5", now=late)
    assert plan_trade(LONG, c, EQUITY, NO_FACTS, S).valid_until == datetime(2026, 11, 5, 21, 0, tzinfo=timezone.utc)


def test_swing_valid_to_the_next_close():
    t = trig(style="swing")
    c = ctx("142.30", "5", daily=[bar("142.30")], now=AFTER_CLOSE)
    assert plan_trade(t, c, EQUITY, NO_FACTS, S).valid_until == datetime(2026, 11, 6, 21, 0, tzinfo=timezone.utc)


def test_invalidate_price_is_past_the_zone():
    assert long_plan().invalidate_price == D("143.85")
    assert short_plan().invalidate_price == D("13.22")


async def test_facts_convert_short_fraction_to_percent():
    from mytrader.providers.yahoo_facts import YahooFacts

    y = YahooFacts(lambda s: {"float": 4e7, "short": 0.19, "earnings": date(2026, 12, 1)})
    f = await y.get("X")
    assert f.short_pct == D("19.00") and f.float_shares == D("40000000.0") and f.next_earnings == date(2026, 12, 1)


async def test_facts_failure_is_all_unknown():
    from mytrader.providers.yahoo_facts import YahooFacts

    def boom(_):
        raise RuntimeError("x")

    assert await YahooFacts(boom).get("X") == NO_FACTS


async def test_facts_nan_is_unknown():
    from mytrader.providers.yahoo_facts import YahooFacts

    y = YahooFacts(lambda s: {"float": float("nan"), "short": None, "earnings": None})
    assert await y.get("X") == NO_FACTS


async def test_facts_are_cached_for_the_day():
    from mytrader.providers.yahoo_facts import YahooFacts

    calls = []
    y = YahooFacts(lambda s: calls.append(s) or {})
    await y.get("X")
    await y.get("X")
    assert calls == ["X"]


def test_an_unchecked_spread_is_stated():
    assert "Spread not checked" in long_plan().warnings
    assert "Spread not checked" not in long_plan(spread_pct=D("0.1")).warnings
