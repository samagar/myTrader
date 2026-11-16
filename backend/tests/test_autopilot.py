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
                   ideas=lambda: {"picks": picks if picks is not None else [_pick("AAA"), _pick("BBB", "short", "swing", "20")]},
                   prices=get_prices, bars_since=bars_since, notes=lambda: ["wait for the first 15 minutes"],
                   market=lambda: {"regime": "Choppy"}, clock=lambda: now["t"],
                   learn=(lambda t, sym, src: notes.append((t, sym, src))) if notes is not None else None)
    return ap, msgs


PLAN = {"summary": "Take the strongest two.", "trades": [
    {"symbol": "AAA", "side": "long", "style": "swing", "stop": 48, "target": 54, "reason": "Trend with volume."},
    {"symbol": "BBB", "side": "short", "style": "swing", "stop": 21, "target": 18, "reason": "Gap down."},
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
    assert "Take the strongest two." in texts[0] and "AAA long swing: Trend with volume." in texts[0] and "BBB short swing: Gap down." in texts[0]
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
    assert len(result) == 1 and "result" in result[0] and "AAA long swing" in result[0] and "BBB short swing" in result[0]


# --- opening range ---------------------------------------------------------------------------

from mytrader.models import Bar
from mytrader.portfolio.calendar import NY

ORB_PLAN = {"summary": "Day trades off the range.", "closes": [], "trades": [
    {"symbol": "AAA", "side": "long", "style": "day", "stop": 49, "target": 53, "reason": "Strong open."},
    {"symbol": "BBB", "side": "short", "style": "day", "stop": 21, "target": 18, "reason": "Weak."}]}


def _range_bars(sym, low, high, n=10):
    base = datetime(2026, 11, 12, 14, 30, tzinfo=timezone.utc)  # 9:30 New York
    from datetime import timedelta
    return [Bar(sym, base + timedelta(minutes=i), D(low), D(high), D(low), D(high), 1000) for i in range(n)]


def orb_build(tmp_path, bars, quotes=None, notes=None):
    ap, msgs = build(tmp_path, ORB_PLAN, picks=[_pick("AAA", "buy", "day"), _pick("BBB", "buy", "day", "20")],
                     prices=quotes, notes=notes)

    async def bars_since(symbols, start, n):
        return {s: bars.get(s, []) for s in symbols}

    ap._bars_since = bars_since
    return ap


@pytest.mark.asyncio
async def test_day_trades_wait_at_the_open_and_enter_on_the_break(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25"), "BBB": _range_bars("BBB", "19.9", "20.1")}
    quotes = {"AAA": D("50.4"), "BBB": D("19.8")}  # AAA broke up (Sonnet bet long); BBB broke down (Sonnet bet short)
    notes = []
    ap = orb_build(tmp_path, bars, quotes, notes)
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)  # 9:33
    res = await ap.execute()
    assert all(r.get("waiting") for r in res) and (await ap.view())["open"] == []
    assert await ap.breakouts() == []  # too early: the range is still forming
    now["t"] = datetime(2026, 11, 12, 14, 41, tzinfo=timezone.utc)  # 9:41
    placed = await ap.breakouts()
    by = {r["symbol"]: r for r in placed}
    assert by["AAA"]["side"] == "long" and by["AAA"]["stop"] == "49.75"
    assert D(by["AAA"]["target"]) == D("51.38")  # 1.5 x the 0.65 stop distance above 50.40, to the cent
    assert by["BBB"]["side"] == "short" and by["BBB"]["stop"] == "20.1" and "with Sonnet" in by["BBB"]["note"]
    assert {r["symbol"] for r in (await ap.view())["open"]} == {"AAA", "BBB"}
    assert await ap.breakouts() == []  # each is settled once
    assert any("opening range" in t for t, _, _ in notes)


@pytest.mark.asyncio
async def test_a_range_that_never_breaks_means_no_trade_after_the_cutoff(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25"), "BBB": _range_bars("BBB", "19.9", "20.1")}
    ap = orb_build(tmp_path, bars, {"AAA": D("50.1"), "BBB": D("20")})
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 50, tzinfo=timezone.utc)  # 9:50, still inside the range
    assert await ap.breakouts() == []
    now["t"] = datetime(2026, 11, 12, 16, 5, tzinfo=timezone.utc)  # 11:05
    res = await ap.breakouts()
    assert len(res) == 2 and not any(r["ok"] for r in res) and "no break" in res[0]["note"]
    assert (await ap.view())["open"] == []


@pytest.mark.asyncio
async def test_a_too_narrow_or_too_wide_range_is_skipped(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "50.00", "50.05"), "BBB": _range_bars("BBB", "19.5", "20.5")}
    ap = orb_build(tmp_path, bars, {"AAA": D("50.5"), "BBB": D("20")})
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 42, tzinfo=timezone.utc)
    res = {r["symbol"]: r for r in await ap.breakouts()}
    assert "too narrow" in res["AAA"]["note"] and "too far" in res["BBB"]["note"]  # BBB range is 5% wide


@pytest.mark.asyncio
async def test_a_late_manual_run_uses_sonnets_own_levels(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap = orb_build(tmp_path, {}, {"AAA": D("50"), "BBB": D("20")})
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 17, 0, tzinfo=timezone.utc)  # noon: no point waiting for a range
    res = await ap.execute()
    assert all(r["ok"] for r in res) and not any(r.get("waiting") for r in res)


@pytest.mark.asyncio
async def test_opening_ranges_show_where_the_price_is_against_the_range(tmp_path):
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25"), "BBB": _range_bars("BBB", "19.9", "20.1", n=3)}
    ap = orb_build(tmp_path, bars, {"AAA": D("50.4"), "BBB": D("20")})
    now["t"] = datetime(2026, 11, 12, 14, 35, tzinfo=timezone.utc)  # 9:35: still forming
    assert await ap.opening_ranges(["AAA"]) == {}
    now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
    out = await ap.opening_ranges(["AAA", "BBB"])
    assert out["AAA"]["state"] == "above" and out["AAA"]["low"] == D("49.75") and "BBB" not in out  # BBB has too few bars


def lean_build(tmp_path, bars, quotes, prior=None, side="short"):
    ap = orb_build(tmp_path, bars, quotes)
    ap._client.messages.plan = {**ORB_PLAN, "trades": [{**ORB_PLAN["trades"][0], "side": side}]}

    async def prior_closes(symbols):
        return {s: D(v) for s, v in (prior or {}).items() if s in symbols}

    ap._prior_closes = prior_closes
    return ap


@pytest.mark.asyncio
async def test_a_break_against_sonnets_bet_is_ignored_until_the_cutoff(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25")}
    ap = lean_build(tmp_path, bars, {"AAA": D("50.6"), "BBB": D("20")}, side="short")  # Sonnet bet short, price broke up
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
    assert await ap.breakouts() == [] and (await ap.view())["open"] == []
    ap._prices = _prices({"AAA": D("49.5")})  # later it breaks down: now it is with the bet
    res = await ap.breakouts()
    assert res and res[0]["ok"] and res[0]["side"] == "short"


def _prices(q):
    async def get(symbols):
        return {s: q[s] for s in symbols if s in q}
    return get


@pytest.mark.asyncio
async def test_only_a_break_against_the_bet_by_the_cutoff_means_no_trade(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap = lean_build(tmp_path, {"AAA": _range_bars("AAA", "49.75", "50.25")}, {"AAA": D("50.6"), "BBB": D("20")}, side="short")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 16, 5, tzinfo=timezone.utc)  # 11:05
    (res,) = await ap.breakouts()
    assert not res["ok"] and "against Sonnet" in res["note"]


@pytest.mark.asyncio
async def test_no_long_day_trade_on_a_gap_down_stock_while_the_market_gaps_down(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25"), "SPY": _range_bars("SPY", "498", "499")}
    ap = lean_build(tmp_path, bars, {"AAA": D("50.6"), "BBB": D("20")}, prior={"AAA": "53", "SPY": "505"}, side="long")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
    (res,) = await ap.breakouts()
    assert not res["ok"] and "gapping down" in res["note"] and (await ap.view())["open"] == []


@pytest.mark.asyncio
async def test_the_same_long_is_taken_when_the_market_is_not_gapping_down(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    bars = {"AAA": _range_bars("AAA", "49.75", "50.25"), "SPY": _range_bars("SPY", "505", "506")}
    ap = lean_build(tmp_path, bars, {"AAA": D("50.6"), "BBB": D("20")}, prior={"AAA": "53", "SPY": "505"}, side="long")
    await ap.plan()
    now["t"] = datetime(2026, 11, 12, 14, 33, tzinfo=timezone.utc)
    await ap.execute()
    now["t"] = datetime(2026, 11, 12, 14, 45, tzinfo=timezone.utc)
    (res,) = await ap.breakouts()
    assert res["ok"] and res["side"] == "long"
