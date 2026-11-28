from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.engine.indicators import DayLevels
from mytrader.engine.regime import Regime
from mytrader.engine.risk import RiskPlan
from mytrader.engine.score import score
from mytrader.engine.setups import MarketContext, Trigger
from mytrader.models import Bar
from mytrader.providers.yahoo_facts import Facts

MID_MORNING = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)  # 10:00 ET
NO_FACTS = Facts(None, None, None)


def regime(label):
    return Regime(label, [], None, None, None, [], [], False)


def ctx(rvol="2", close="102", prior="100", now=MID_MORNING):
    b = Bar("X", now, D(close), D(close), D(close), D(close), 1)
    return MarketContext("X", now, [b], [], DayLevels(D(prior), D(prior), D(prior)), None,
                         D(rvol) if rvol else None, D(1))


def plan(rr="2"):
    d = D(1)
    return RiskPlan(d, d, d, d, D(rr), 1, d, MID_MORNING, d, [])


def trig(side="long", style="intraday"):
    return Trigger("s", style, side, D(1), D(1), ["Reason one"])


def test_base_score_is_50():
    assert score(trig(), plan(), ctx(), None, NO_FACTS).score == 50


def test_regime_alignment_adds_15():
    assert score(trig(), plan(), ctx(), regime("Trend up"), NO_FACTS).score == 65


def test_regime_against_subtracts_15():
    assert score(trig(), plan(), ctx(), regime("Trend down"), NO_FACTS).score == 35


def test_choppy_changes_nothing():
    assert score(trig(), plan(), ctx(), regime("Choppy"), NO_FACTS).score == 50


def test_rvol_of_three_adds_10():
    assert score(trig(), plan(), ctx(rvol="3"), None, NO_FACTS).score == 60


def test_unknown_rvol_adds_nothing():
    assert score(trig(), plan(), ctx(rvol=None), None, NO_FACTS).score == 50


def test_reward_risk_of_2_5_adds_10():
    assert score(trig(), plan("2.5"), ctx(), None, NO_FACTS).score == 60


def test_relative_strength_on_the_long_side_adds_10():
    assert score(trig(), plan(), ctx(), None, NO_FACTS, spy_change_pct=D("1")).score == 60


def test_relative_weakness_helps_a_short():
    s = score(trig("short"), plan(), ctx(close="98"), None, NO_FACTS, spy_change_pct=D("1"))
    assert s.score == 60


def test_beating_backtest_adds_5():
    assert score(trig(), plan(), ctx(), None, NO_FACTS, beating_backtest=True).score == 55


def test_first_five_minutes_subtracts_10():
    t = datetime(2026, 11, 5, 14, 33, tzinfo=timezone.utc)
    assert score(trig(), plan(), ctx(now=t), None, NO_FACTS).score == 40


def test_midday_subtracts_10():
    t = datetime(2026, 11, 5, 17, 0, tzinfo=timezone.utc)
    assert score(trig(), plan(), ctx(now=t), None, NO_FACTS).score == 40


def test_swing_has_no_time_penalty():
    t = datetime(2026, 11, 5, 17, 0, tzinfo=timezone.utc)
    assert score(trig(style="swing"), plan(), ctx(now=t), None, NO_FACTS).score == 50


def test_score_clamps_at_100():
    s = score(trig(), plan("3"), ctx(rvol="5"), regime("Trend up"), NO_FACTS,
              spy_change_pct=D("-1"), beating_backtest=True)
    assert s.score == 100


def test_checklist_lists_each_reason():
    s = score(trig(), plan("3"), ctx(), regime("Trend down"), NO_FACTS)
    assert ("Reason one", True) in [(c.text, c.ok) for c in s.checklist]
    assert any(not c.ok and "market" in c.text.lower() for c in s.checklist)


def test_short_in_uptrend_below_65_is_dropped():
    assert score(trig("short"), plan(), ctx(), regime("Trend up"), NO_FACTS) is None


def test_a_strong_short_in_an_uptrend_can_pass():
    s = score(trig("short"), plan("3"), ctx(rvol="5", close="97"), regime("Trend up"), NO_FACTS,
              spy_change_pct=D("1"), beating_backtest=True)
    assert s is not None and s.score >= 65


def swing_ctx(volume, close="103", prior="100"):
    now = MID_MORNING
    bars = [Bar("X", now - timedelta(days=i + 1), D(prior), D(prior), D(prior), D(prior), 1000) for i in range(25, 0, -1)]
    bars.append(Bar("X", now, D(prior), D(close), D(prior), D(close), volume))
    return MarketContext("X", now, [], bars, DayLevels(D(prior), D(prior), D(prior)), None, None, D(1))


def test_swing_can_reach_the_alert_score():
    s = score(trig(style="swing"), plan("3"), swing_ctx(3000), regime("Trend up"), NO_FACTS,
              spy_change_pct=D("1"), beating_backtest=True)
    assert s.score >= 80
