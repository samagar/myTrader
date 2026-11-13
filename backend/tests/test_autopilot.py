from datetime import datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.ai.ledger import AiLedger
from mytrader.config import Settings
from mytrader.db import Base, make_engine
from mytrader.engine.autopilot import Autopilot
from mytrader.portfolio.paper import AutoAccount, AutoTrade, PaperBook

DAY = "2026-11-12"  # a Thursday session
now = {"t": datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)}  # 9:20 New York


def _pick(sym, side="buy", style="swing", close="50", atr="3"):
    return {"symbol": sym, "side": side, "style": style, "setup": "trend", "conviction": 80, "close": D(close), "atr_pct": D(atr),
            "change_pct": D("1"), "news_lean": "neutral", "plan": {"stop": "48", "target": "54"}, "why": ["x"], "against": [], "news": []}


class FakeMessages:
    def __init__(self, plan):
        self.plan, self.calls = plan, []

    async def create(self, **kw):
        self.calls.append(kw)
        block = SimpleNamespace(type="tool_use", name="submit_plan", input=self.plan, id="t1")
        return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=1000, output_tokens=300), stop_reason="tool_use")


def build(tmp_path, plan, picks=None, prices=None, key=True, notes=None):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    book = PaperBook(e, lambda: now["t"], lambda: D("1"), account=AutoAccount, trade=AutoTrade)
    msgs = FakeMessages(plan)
    client = SimpleNamespace(messages=msgs) if key else None
    quotes = prices if prices is not None else {"AAA": D("50"), "BBB": D("20")}

    async def get_prices(symbols):
        return {s: quotes[s] for s in symbols if s in quotes}

    async def bars_since(symbols, start, n):
        return {}

    ap = Autopilot(e, book, client, AiLedger(e, Settings(), lambda: now["t"]),
                   ideas=lambda: {"picks": picks if picks is not None else [_pick("AAA"), _pick("BBB", "short", "day", "20")]},
                   prices=get_prices, bars_since=bars_since, notes=lambda: ["wait for the first 15 minutes"],
                   market=lambda: {"regime": "Choppy"}, clock=lambda: now["t"],
                   learn=(lambda t, sym, src: notes.append((t, sym, src))) if notes is not None else None)
    return ap, msgs


PLAN = {"summary": "Take the strongest two.", "trades": [
    {"symbol": "AAA", "side": "long", "style": "swing", "stop": 48, "target": 54, "reason": "Trend with volume."},
    {"symbol": "BBB", "side": "short", "style": "day", "stop": 21, "target": 18, "reason": "Gap down."},
    {"symbol": "ZZZ", "side": "long", "style": "day", "stop": 1, "target": 3, "reason": "Not in the list."}],
    "closes": []}


@pytest.mark.asyncio
async def test_plan_is_saved_and_unknown_symbols_are_dropped(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap, msgs = build(tmp_path, PLAN)
    plan = await ap.plan()
    assert [t["symbol"] for t in plan["trades"]] == ["AAA", "BBB"]
    rec = ap.days()[0]
    assert rec["day"] == DAY and rec["status"] == "planned" and rec["summary"] == "Take the strongest two."
    sent = msgs.calls[0]
    assert sent["tools"][0]["name"] == "submit_plan" and "tool_choice" not in sent and "AAA" in sent["messages"][0]["content"]


@pytest.mark.asyncio
async def test_execute_sizes_by_risk_and_caps_the_position(tmp_path):
    ap, _ = build(tmp_path, PLAN)
    await ap.plan()
    results = await ap.execute()
    opened = {r["symbol"]: r for r in results if r["ok"]}
    # 1% of $20,000 = $200 of risk. AAA: $2 stop distance -> 100 shares ($5,000, under the 35% cap of $7,000)
    assert opened["AAA"]["qty"] == 100
    # BBB: $1 stop distance -> 200 shares would be $4,000; fits
    assert opened["BBB"]["qty"] == 200
    view = await ap.view()
    assert {r["symbol"] for r in view["open"]} == {"AAA", "BBB"}
    assert ap.days()[0]["status"] == "executed"


@pytest.mark.asyncio
async def test_a_tight_stop_is_capped_at_35_percent_of_the_account(tmp_path):
    plan = {"summary": "s", "trades": [{"symbol": "AAA", "side": "long", "style": "swing", "stop": 49.9, "target": 55, "reason": "r"}], "closes": []}
    ap, _ = build(tmp_path, plan)
    await ap.plan()
    (r,) = [x for x in await ap.execute() if x["ok"]]
    assert r["qty"] == 140  # $200 risk / $0.10 would be 2,000 shares; 35% of $20,000 is $7,000 = 140 shares


@pytest.mark.asyncio
async def test_a_plan_with_a_close_ends_that_position(tmp_path):
    ap, _ = build(tmp_path, PLAN)
    await ap.plan()
    await ap.execute()
    ap.book.view({})
    nxt = {"summary": "Take profits.", "trades": [], "closes": [{"symbol": "AAA", "reason": "Thesis played out."}]}
    ap._client.messages.plan = nxt
    now["t"] = datetime(2026, 11, 13, 14, 20, tzinfo=timezone.utc)  # next session
    await ap.plan()
    now["t"] = datetime(2026, 11, 13, 14, 35, tzinfo=timezone.utc)
    res = await ap.execute()
    assert res[0]["action"] == "close" and res[0]["ok"]
    assert {r["symbol"] for r in (await ap.view())["open"]} == {"BBB"}


@pytest.mark.asyncio
async def test_tick_plans_at_915_and_places_orders_at_931_once(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 10, tzinfo=timezone.utc)  # 9:10
    ap, msgs = build(tmp_path, PLAN)
    await ap.tick()
    assert ap.days() == []  # too early
    now["t"] = datetime(2026, 11, 12, 14, 16, tzinfo=timezone.utc)  # 9:16
    assert await ap.tick() == "planned"
    assert len(msgs.calls) == 1
    now["t"] = datetime(2026, 11, 12, 14, 30, tzinfo=timezone.utc)  # 9:30, market not yet open for fills
    assert await ap.tick() == "planned"
    now["t"] = datetime(2026, 11, 12, 14, 32, tzinfo=timezone.utc)  # 9:32
    await ap.tick()
    assert ap.days()[0]["status"] == "executed"
    await ap.tick()
    assert len(msgs.calls) == 1  # never asks twice in a day


@pytest.mark.asyncio
async def test_a_weekend_and_a_disabled_autopilot_do_nothing(tmp_path):
    ap, msgs = build(tmp_path, PLAN)
    now["t"] = datetime(2026, 11, 14, 15, 0, tzinfo=timezone.utc)  # Saturday
    await ap.tick()
    now["t"] = datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc)
    ap.set_enabled(False)
    await ap.tick()
    assert msgs.calls == [] and ap.days() == []
    ap.set_enabled(True)
    await ap.tick()
    assert len(msgs.calls) == 1


@pytest.mark.asyncio
async def test_without_a_key_nothing_is_planned_and_the_reason_is_given(tmp_path):
    now["t"] = datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc)
    ap, _ = build(tmp_path, PLAN, key=False)
    assert "ANTHROPIC_API_KEY" in ap.unavailable()
    await ap.tick()
    assert ap.days() == []


@pytest.mark.asyncio
async def test_an_order_the_price_has_passed_is_reported_not_placed(tmp_path):
    ap, _ = build(tmp_path, PLAN, prices={"AAA": D("47"), "BBB": D("20")})
    await ap.plan()
    res = {r["symbol"]: r for r in await ap.execute()}
    assert not res["AAA"]["ok"] and "past" in res["AAA"]["note"]
    assert res["BBB"]["ok"]


@pytest.mark.asyncio
async def test_each_days_decisions_and_a_lesson_are_written_to_learn(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    notes = []
    plan = {**PLAN, "learning": "Gap-down shorts followed through when volume was heavy."}
    ap, _ = build(tmp_path, plan, notes=notes)
    await ap.plan()
    await ap.execute()
    texts = [t for t, _, src in notes if src == "autopilot"]
    assert len(texts) == 2
    assert "Take the strongest two." in texts[0] and "AAA long swing: Trend with volume." in texts[0] and "BBB short day: Gap down." in texts[0]
    assert texts[1].startswith("Autopilot lesson 2026-11-12: Gap-down shorts")
    assert all(len(t) <= 600 for t in texts)


@pytest.mark.asyncio
async def test_results_are_written_once_after_the_close(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    notes = []
    ap, _ = build(tmp_path, PLAN, notes=notes)
    await ap.plan()
    await ap.execute()
    before = len(notes)
    now["t"] = datetime(2026, 11, 12, 20, 0, tzinfo=timezone.utc)  # 3:00 pm, market still open
    await ap._review_due()
    assert len(notes) == before
    now["t"] = datetime(2026, 11, 12, 21, 30, tzinfo=timezone.utc)  # 4:30 pm
    await ap._review_due()
    await ap._review_due()
    result = [t for t, _, _ in notes[before:]]
    assert len(result) == 1 and "result" in result[0] and "AAA long swing" in result[0] and "BBB short day" in result[0]
