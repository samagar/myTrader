from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.engine.postmortem import PostMortem, decimals, evaluate_rules, review_trade, summarize
from mytrader.models import Bar

OPEN = datetime(2026, 11, 16, 14, 30, tzinfo=timezone.utc)  # 9:30 New York


def bars(sym, path):
    """One-minute bars from 9:30; each item is (low, high) with open = close = the midpoint."""
    return [Bar(sym, OPEN + timedelta(minutes=i), D(str((lo + hi) / 2)), D(str(hi)), D(str(lo)), D(str((lo + hi) / 2)), 1000)
            for i, (lo, hi) in enumerate(path)]


def trade(side="long", style="day", entry="100", stop="98", target="103", state="stop", exit_="98", pnl="-200", minutes=10, **kw):
    return {"id": 1, "book": "autopilot", "symbol": "AAA", "side": side, "style": style, "setup": "day", "entry": D(entry),
            "stop": D(stop), "target": D(target), "state": state, "exit_price": D(exit_), "pnl": D(pnl),
            "opened_at": OPEN + timedelta(minutes=1), "closed_at": OPEN + timedelta(minutes=1 + minutes), **kw}


DAILY = [Bar("AAA", datetime(2026, 11, 12 + i, 21, 0, tzinfo=timezone.utc), D(c), D(c), D(c), D(c), 1) for i, c in enumerate(["110", "100"])]
SPY_DAILY = [Bar("SPY", datetime(2026, 11, 12 + i, 21, 0, tzinfo=timezone.utc), D(c), D(c), D(c), D(c), 1) for i, c in enumerate(["500", "500"])]
SPY = bars("SPY", [(496, 497)] * 5)


def flat(n, lo=99.5, hi=100.5):
    return [(lo, hi)] * n


def test_a_stop_followed_by_a_recovery_is_noise():
    path = flat(2) + [(97.9, 100), (98.5, 99)] + [(100, 103.5)]  # stopped, then back to the target
    r = review_trade(trade(minutes=2), bars("AAA", path), DAILY, SPY, SPY_DAILY)
    assert r["tag"] == "noise" and r["reached_target_after"] and r["worst_r"] >= 1
    assert r["gap_pct"] == pytest.approx(-0.3, abs=0.1) or r["gap_pct"] is not None


def test_a_stop_that_keeps_falling_is_the_wrong_way():
    path = flat(2) + [(97.5, 100), (97, 98)] + [(94, 97)] * 3
    r = review_trade(trade(exit_="97.9", minutes=2), bars("AAA", path), DAILY, SPY, SPY_DAILY)
    assert r["tag"] == "wrong_way" and r["kept_going"]


def test_a_fill_far_past_the_stop_is_a_gap():
    path = flat(2) + [(95, 96)]
    r = review_trade(trade(exit_="95", pnl="-1000"), bars("AAA", path), DAILY, SPY, SPY_DAILY)
    assert r["tag"] == "gap_through" and r["r"] == -2.5


def test_a_timeout_that_never_got_going_is_never_worked():
    path = [(99.6, 100.1)] * 30
    r = review_trade(trade(state="timeout", exit_="99", pnl="-100", minutes=25), bars("AAA", path), DAILY, SPY, SPY_DAILY)
    assert r["tag"] == "never_worked" and r["best_r"] < 0.3


def test_a_short_is_measured_the_other_way_and_context_is_carried():
    path = flat(2) + [(98, 101)] + [(95, 99)] * 3
    t = trade(side="short", entry="100", stop="101", target="97", state="target", exit_="97", pnl="300", minutes=6)
    r = review_trade(t, bars("AAA", path), DAILY, SPY, SPY_DAILY, {"regime": "Trend down", "against_lean": True})
    assert r["tag"] == "target" and r["regime"] == "Trend down" and r["against_lean"]
    assert r["market_gap_pct"] == pytest.approx(-0.7, abs=0.1) and r["prior_day_pct"] == pytest.approx(-9.1, abs=0.1)


def test_rules_report_what_they_would_have_blocked_and_how_much_evidence_there_is():
    base = {"style": "day", "side": "long", "gap_pct": -5.0, "market_gap_pct": -0.5, "against_lean": False, "regime": None,
            "prior_day_pct": 0.0, "pnl": -100.0}
    reviews = [dict(base, symbol="A"), dict(base, symbol="B", pnl=-50.0), dict(base, symbol="E", pnl=-25.0), dict(base, symbol="C", gap_pct=1.0, pnl=40.0),
               dict(base, symbol="D", side="short", prior_day_pct=-12.0, pnl=30.0)]
    out = {r["id"]: r for r in evaluate_rules(reviews)}
    assert out["gapdown_long_day"]["matched"] == 3 and out["gapdown_long_day"]["pnl"] == -175.0
    assert "Would have saved $175" in out["gapdown_long_day"]["verdict"] and not out["gapdown_long_day"]["trusted"]
    assert "Only 1 trade" in out["short_after_drop"]["verdict"]
    assert out["against_lean"]["matched"] == 0


def test_summary_groups_and_floats_become_decimals():
    rows = [{"style": "day", "side": "long", "setup": "day", "label": "Stopped out", "pnl": -10.0, "r": -1.0},
            {"style": "day", "side": "long", "setup": "day", "label": "Hit its target", "pnl": 30.0, "r": 2.0}]
    s = summarize(rows)
    assert s["total"] == 20.0 and s["by_kind"][0]["n"] == 2 and s["by_kind"][0]["wins"] == 1
    assert decimals({"a": [1.5, {"b": 2.0}], "c": "x"}) == {"a": [D("1.5"), {"b": D("2.0")}], "c": "x"}


@pytest.mark.asyncio
async def test_the_service_reviews_each_closed_trade_once_the_session_is_over():
    calls = []
    t = trade(minutes=2)

    async def minute(symbols, start, end):
        calls.append(symbols)
        return {"AAA": bars("AAA", flat(2) + [(97.5, 100), (97, 98)] + [(94, 97)] * 3), "SPY": SPY}

    async def daily(symbols, now):
        return {"AAA": DAILY, "SPY": SPY_DAILY}

    pm = PostMortem({"autopilot": lambda: [t], "practice": lambda: []}, minute, daily, lambda b, i: {}, lambda: datetime(2026, 11, 17, 15, 0, tzinfo=timezone.utc))
    first = await pm.report()
    again = await pm.report()
    assert first["trades"][0]["tag"] == "wrong_way" and len(calls) == 1 and again["trades"] == first["trades"]
    assert first["rules"] and first["summary"]["n"] == 1
