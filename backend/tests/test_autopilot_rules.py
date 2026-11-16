from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.autopilot_rules import RuleBook, check
from mytrader.engine.postmortem import PostMortem, clean_advice, rule_change
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from tests.test_autopilot import ORB_PLAN, _pick, _range_bars, lean_build, now, orb_build
from tests.test_postmortem import DAILY, SPY, SPY_DAILY, bars, flat, trade


def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/r.db")
    Base.metadata.create_all(e)
    return RuleBook(e, lambda: datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc))


def test_rules_have_defaults_and_changes_are_validated_and_logged(tmp_path):
    rb = book(tmp_path)
    assert rb.values()["orb_minutes"] == D("10") and rb.values()["orb_direction"] is True
    change = rb.set("orb_minutes", "15", "Longer range")
    assert change["from"] == "10min" and change["to"] == "15min" and rb.values()["orb_minutes"] == D("15")
    rb.set("orb_direction", "off")
    assert rb.values()["orb_direction"] is False
    rb.set("day_stall_minutes", "0")  # zero means off for this one
    for key, value in (("nope", "1"), ("orb_minutes", "2"), ("orb_minutes", "abc"), ("risk_pct", "50"), ("orb_direction", "maybe")):
        with pytest.raises(ValueError):
            check(key, value)
    view = rb.view()
    assert next(r for r in view["rules"] if r["key"] == "orb_minutes")["changed"] is True
    assert view["log"][0]["key"] == "day_stall_minutes" and any(x["reason"] == "Longer range" for x in view["log"])


def test_a_suggestion_keeps_its_rule_only_when_the_rule_is_real_and_in_range(tmp_path):
    cur = book(tmp_path).values()
    ok = rule_change("gapdown_pct", "3", cur)
    assert ok["to"] == "3%" and ok["from"] == "2%"
    assert rule_change("made_up", "1", cur) is None and rule_change("risk_pct", "99", cur) is None
    raw = {"went_wrong": ["a"], "why": ["b"], "learnings": ["c"], "suggestions": [
        {"change": "Raise the gap-down size to 3%.", "goal": "losses", "evidence": "x", "confidence": "low", "rule": {"key": "gapdown_pct", "value": "3"}},
        {"change": "Do something vague about timing.", "goal": "profits", "evidence": "y", "confidence": "low", "rule": {"key": "bogus", "value": "1"}}]}
    out = clean_advice(raw, cur)["suggestions"]
    assert out[0]["rule"]["key"] == "gapdown_pct" and out[1]["rule"] is None


def with_rules(ap, tmp_path, **changes):
    rb = book(tmp_path)
    for k, v in changes.items():
        rb.set(k, v)
    ap._rules = rb.values
    return rb


@pytest.mark.asyncio
async def test_turning_the_direction_rule_off_lets_a_break_against_the_bet_in(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap = lean_build(tmp_path, {"AAA": _range_bars("AAA", "49.75", "50.25")}, {"AAA": D("50.6"), "BBB": D("20")}, side="short")
    with_rules(ap, tmp_path, orb_direction="off")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
    (res,) = await ap.breakouts()
    assert res["ok"] and res["side"] == "long" and "against Sonnet" in res["note"]


@pytest.mark.asyncio
async def test_the_gap_rule_can_be_turned_off_or_loosened(tmp_path):
    for changes in ({"gapdown_long_skip": "off"}, {"gapdown_pct": "10"}):
        now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
        bars_ = {"AAA": _range_bars("AAA", "49.75", "50.25"), "SPY": _range_bars("SPY", "498", "499")}
        ap = lean_build(tmp_path, bars_, {"AAA": D("50.6"), "BBB": D("20")}, prior={"AAA": "53", "SPY": "505"}, side="long")
        with_rules(ap, tmp_path, **changes)
        await ap.plan()
        now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
        await ap.execute()
        now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
        (res,) = await ap.breakouts()
        assert res["ok"], changes
        tmp_path = tmp_path / "again"
        tmp_path.mkdir()


@pytest.mark.asyncio
async def test_a_longer_opening_range_waits_longer_and_a_bigger_reward_moves_the_target(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars_ = {"AAA": _range_bars("AAA", "49.75", "50.25", n=20), "BBB": _range_bars("BBB", "19.9", "20.1")}
    ap = orb_build(tmp_path, bars_, {"AAA": D("50.4"), "BBB": D("20")})
    ap._client.messages.plan = {**ORB_PLAN, "trades": [ORB_PLAN["trades"][0]]}
    with_rules(ap, tmp_path, orb_minutes="15", orb_reward="2")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 42, tzinfo=timezone.utc)  # 9:42: the 10-minute range would be done, the 15-minute one is not
    assert await ap.breakouts() == []
    now["t"] = datetime(2026, 11, 12, 14, 46, tzinfo=timezone.utc)
    (res,) = await ap.breakouts()
    assert res["ok"] and D(res["target"]) == D("51.70")  # 2 x the 0.65 stop distance above 50.40


@pytest.mark.asyncio
async def test_a_day_trade_that_stalls_is_closed_when_that_rule_is_on(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap = orb_build(tmp_path, {}, {"AAA": D("50"), "BBB": D("20")})
    with_rules(ap, tmp_path, day_stall_minutes="30")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)  # noon: use Sonnet's own levels, no range wait
    await ap.execute()
    opened = ap.book.view({})["open"]
    assert len(opened) == 2
    flat_bars = {r["symbol"]: [SimpleNamespace(ts=r["opened_at"] + timedelta(minutes=m), high=r["entry"] + D("0.01"), low=r["entry"] - D("0.01"), close=r["entry"])
                                for m in range(1, 40)] for r in opened}
    now["t"] = datetime(2026, 11, 12, 17, 45, tzinfo=timezone.utc)
    ap._stall_exits(flat_bars)
    assert ap.book.view({})["open"] == []


# --- the post-mortem chat and applying a change --------------------------------------------------

class ChatMessages:
    def __init__(self):
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        if kw.get("tools") and kw["tools"][0]["name"] == "submit_review":
            block = SimpleNamespace(type="tool_use", name="submit_review", id="1", input={
                "went_wrong": ["w"], "why": ["y"], "learnings": ["l"], "suggestions": []})
            return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=1, output_tokens=1))
        blocks = [SimpleNamespace(type="text", text="A wider range would have skipped INTC."),
                  SimpleNamespace(type="tool_use", name="propose_rule_changes", id="2", input={"changes": [
                      {"key": "orb_max_width_pct", "value": "2", "reason": "Wide ranges failed."}, {"key": "bogus", "value": "1", "reason": "x"}]})]
        return SimpleNamespace(content=blocks, usage=SimpleNamespace(input_tokens=1, output_tokens=1))


def pm_with_rules(tmp_path, notes):
    rb = book(tmp_path)
    msgs = ChatMessages()

    async def minute(symbols, start, end):
        return {"AAA": bars("AAA", flat(2) + [(97.5, 100), (97, 98)] + [(94, 97)] * 3), "SPY": SPY}

    async def daily(symbols, now_):
        return {"AAA": DAILY, "SPY": SPY_DAILY}

    pm = PostMortem({"autopilot": lambda: [trade(minutes=2)], "practice": lambda: []}, minute, daily, lambda b, i: {},
                    lambda: datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc), client=SimpleNamespace(messages=msgs), ledger=None,
                    learn=lambda t, s, src: notes.append((t, s, src)), rules=rb)
    return pm, rb, msgs


@pytest.mark.asyncio
async def test_chat_needs_a_review_then_returns_only_valid_proposals_and_applies_nothing(tmp_path):
    notes = []
    pm, rb, msgs = pm_with_rules(tmp_path, notes)
    with pytest.raises(ValueError):
        await pm.chat([{"role": "user", "content": "hi"}])
    await pm.run()
    out = await pm.chat([{"role": "user", "content": "Should we widen the range?"}])
    assert out["reply"].startswith("A wider range") and [p["key"] for p in out["proposals"]] == ["orb_max_width_pct"]
    assert out["proposals"][0]["to"] == "2%" and rb.values()["orb_max_width_pct"] == D("4")  # still unchanged
    assert "adjustable rules" in msgs.calls[-1]["system"].lower()
    with pytest.raises(ValueError):
        await pm.chat([{"role": "assistant", "content": "x"}])


@pytest.mark.asyncio
async def test_applying_a_proposal_changes_the_rule_logs_it_and_writes_a_learning(tmp_path):
    notes = []
    pm, rb, _ = pm_with_rules(tmp_path, notes)
    change = pm.apply("orb_max_width_pct", "2", "Wide ranges failed.")
    assert change["from"] == "4%" and change["to"] == "2%" and rb.values()["orb_max_width_pct"] == D("2")
    assert notes[0][2] == "postmortem" and "Rule changed 2026-11-17" in notes[0][0] and "Wide ranges failed." in notes[0][0]
    with pytest.raises(ValueError):
        pm.apply("risk_pct", "50")


def test_the_rules_can_be_read_and_changed_over_the_api(demo_client):
    rules = demo_client.get("/api/autopilot/rules").json()
    assert next(r for r in rules["rules"] if r["key"] == "orb_minutes")["value"] == "10min"
    r = demo_client.post("/api/autopilot/rules", json={"key": "orb_minutes", "value": "15", "reason": "test"})
    assert r.status_code == 200 and r.json()["change"]["to"] == "15min"
    assert next(x for x in r.json()["rules"] if x["key"] == "orb_minutes")["changed"] is True
    assert demo_client.post("/api/autopilot/rules", json={"key": "risk_pct", "value": "50"}).status_code == 422
    assert demo_client.post("/api/postmortem/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 409
