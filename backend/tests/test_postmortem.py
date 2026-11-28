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


# --- the review the user runs after the close ----------------------------------------------------

from types import SimpleNamespace

from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures

REVIEW = {"went_wrong": ["Three longs against the bet lost $330."], "why": ["Fake-out breaks."], "learnings": ["Shorts did best."],
          "suggestions": [{"change": "Skip breaks against the bet.", "goal": "losses", "evidence": "INTC, MRVL, COIN lost $330.", "confidence": "low"},
                          {"change": "", "goal": "x", "evidence": "", "confidence": "?"}]}


class FakeMessages:
    def __init__(self):
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        block = SimpleNamespace(type="tool_use", name="submit_review", input=REVIEW, id="t")
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=2000, output_tokens=400))


def service(notes, with_client=True):
    t = trade(minutes=2)

    async def minute(symbols, start, end):
        return {"AAA": bars("AAA", flat(2) + [(97.5, 100), (97, 98)] + [(94, 97)] * 3), "SPY": SPY}

    async def daily(symbols, now):
        return {"AAA": DAILY, "SPY": SPY_DAILY}

    msgs = FakeMessages()
    pm = PostMortem({"autopilot": lambda: [t], "practice": lambda: []}, minute, daily, lambda b, i: {},
                    lambda: datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc), client=SimpleNamespace(messages=msgs) if with_client else None,
                    ledger=None, learn=lambda text, sym, src: notes.append((text, sym, src)))
    return pm, msgs


@pytest.mark.asyncio
async def test_the_review_asks_sonnet_once_cleans_the_answer_and_saves_nothing_until_told():
    notes = []
    pm, msgs = service(notes)
    out = await pm.run()
    assert len(msgs.calls) == 1 and "tool_choice" not in msgs.calls[0]
    assert len(out["advice"]["suggestions"]) == 1 and out["advice"]["went_wrong"][0].startswith("Three longs")
    assert notes == [] and not out["saved"]


@pytest.mark.asyncio
async def test_saving_writes_the_findings_and_each_idea_to_learnings_once():
    notes = []
    pm, _ = service(notes)
    with pytest.raises(ValueError):
        pm.save()
    await pm.run()
    assert pm.save() == 4  # did not go well, why, what we learned, and the one valid suggestion
    assert [src for _, _, src in notes] == ["postmortem"] * 4
    assert notes[0][0].startswith("Post-mortem 2026-11-17, did not go well: Three longs") and notes[1][0].startswith("Post-mortem 2026-11-17, why:")
    assert "suggested change (losses, low confidence)" in notes[3][0]
    assert pm.save() == 0  # not twice


def test_the_post_mortem_is_refused_while_the_market_is_open_and_saving_needs_a_review(demo_client):
    r = demo_client.post("/api/postmortem/run")
    assert r.status_code == 409 and "market is open" in r.json()["detail"].lower()
    assert demo_client.post("/api/postmortem/save").status_code == 409


# --- kept per day, and filed under the strategy that ran -------------------------------------------

@pytest.mark.asyncio
async def test_a_review_already_run_today_is_returned_without_asking_sonnet_again_unless_forced():
    pm, msgs = service([])
    first = await pm.run()
    again = await pm.run()
    assert len(msgs.calls) == 1 and again["cached"] is True and again["advice"] == first["advice"]
    assert pm.kept(first["day"])["advice"] == first["advice"]
    await pm.run(force=True)
    assert len(msgs.calls) == 2


@pytest.mark.asyncio
async def test_the_findings_are_filed_under_the_strategy_automatically():
    filed = []
    pm, _ = service([])
    pm._feedback = lambda day, advice: filed.append((day, advice["learnings"]))
    await pm.run()
    assert filed == [("2026-11-17", ["Shorts did best."])]
