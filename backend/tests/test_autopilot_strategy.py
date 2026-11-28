from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.autopilot_rules import DEFAULTS
from mytrader.engine.autopilot_strategy import StrategyBook, describe, stats, tighten, trade_strategies
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from tests.test_autopilot import PLAN, build, now

TODAY = datetime(2026, 11, 17, 15, 0, tzinfo=timezone.utc)  # Tuesday


@pytest.fixture
def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/s.db")
    Base.metadata.create_all(e)
    return StrategyBook(e, lambda: TODAY)


def test_defensive_halves_risk_and_cuts_trades_and_size():
    out = tighten(dict(DEFAULTS), "defensive")
    assert out["risk_pct"] == D("0.5") and out["max_new_trades"] == 4 and out["max_position_pct"] == 20


def test_a_strategy_never_loosens_a_rule_the_book_already_set_tighter():
    tight = {**DEFAULTS, "risk_pct": D("0.25"), "max_new_trades": D("2"), "max_position_pct": D("15")}
    out = tighten(tight, "defensive")
    assert out["risk_pct"] == D("0.25") and out["max_new_trades"] == 2 and out["max_position_pct"] == 15
    assert tighten(dict(DEFAULTS), "orb") == dict(DEFAULTS)


def test_the_schedule_prefers_a_date_then_a_weekday_then_the_default(book):
    tue = date(2026, 11, 17)
    assert book.for_day(tue) == "orb"
    book.set("default", "swing")
    assert book.for_day(tue) == "swing"
    book.set("tue", "defensive")
    assert book.for_day(tue) == "defensive"
    book.set("2026-11-17", "orb")
    assert book.for_day(tue) == "orb"
    assert book.for_day(date(2026, 11, 24)) == "defensive"  # the next Tuesday still follows the weekday
    book.clear("2026-11-17")
    assert book.for_day(tue) == "defensive"


def test_the_schedule_refuses_nonsense(book):
    with pytest.raises(ValueError, match="Unknown"):
        book.set("mon", "yolo")
    with pytest.raises(ValueError, match="weekday"):
        book.set("someday", "swing")
    with pytest.raises(ValueError, match="passed"):
        book.set("2026-11-10", "swing")


def test_the_view_lists_weekdays_and_upcoming_dates(book):
    book.set("wed", "swing")
    book.set("2026-11-20", "defensive")
    v = book.view(date(2026, 11, 17))
    assert v["weekdays"] == [None, None, "swing", None, None] and v["days"] == [{"day": "2026-11-20", "strategy": "defensive"}] and v["today"] == "orb"


def _row(i, pnl, r, day):
    return {"id": i, "pnl": D(pnl), "r_multiple": D(r), "closed_at": TODAY + timedelta(days=day)}


def test_stats_count_wins_drawdown_and_the_running_total():
    s = stats([_row(1, "100", "1", 0), _row(2, "-50", "-1", 1), _row(3, "-150", "-1", 2), _row(4, "60", "0.5", 3)])
    assert s["trades"] == 4 and s["win_rate"] == D("0.500") and s["net"] == D("-40")
    assert s["profit_factor"] == D("0.80") and s["max_drawdown"] == D("-200")
    assert s["curve"] == [D("100"), D("50"), D("-100"), D("-40")] and s["expectancy_r"] == D("-0.12")
    assert stats([])["win_rate"] is None and stats([])["trades"] == 0


def test_each_trade_belongs_to_the_strategy_of_the_day_that_placed_it():
    days = [{"plan": {"strategy": "swing"}, "results": [{"trade_id": 1, "ok": True}, {"trade_id": 2, "ok": False}]},
            {"plan": {}, "results": [{"trade_id": 3, "ok": True}]}]
    assert trade_strategies(days) == {1: "swing", 3: "orb"}


def test_describe_splits_the_record_by_strategy(book):
    days = [{"plan": {"strategy": "swing"}, "results": [{"trade_id": 1, "ok": True}]}, {"plan": {}, "results": [{"trade_id": 2, "ok": True}]}]
    out = describe(book, [_row(1, "100", "1", 0), _row(2, "-30", "-1", 1)], days, date(2026, 11, 17))
    by = {s["id"]: s for s in out["strategies"]}
    assert by["swing"]["stats"]["net"] == D("100") and by["orb"]["stats"]["net"] == D("-30") and by["defensive"]["stats"]["trades"] == 0
    assert by["orb"]["active_today"] and not by["swing"]["active_today"]


@pytest.mark.asyncio
async def test_swing_only_drops_day_trades_from_the_plan_and_the_day_records_its_strategy(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    plan = {**PLAN, "trades": [*PLAN["trades"][:2], {"symbol": "AAA2", "side": "long", "style": "day", "stop": 1, "target": 3, "reason": "Day."}]}
    ap, msgs = build(tmp_path, plan, picks=[
        {"symbol": s, "side": "buy", "style": "swing", "setup": "trend", "conviction": 80, "close": D("50"), "atr_pct": D("3"), "change_pct": D("1"),
         "news_lean": "neutral", "plan": {"stop": "48", "target": "54"}, "why": ["x"], "against": [], "news": []} for s in ("AAA", "BBB", "AAA2")])
    ap._strategy = lambda day: "swing"
    out = await ap.plan()
    assert [t["style"] for t in out["trades"]] == ["swing", "swing"] and out["strategy"] == "swing"
    assert ap.days()[0]["plan"]["strategy"] == "swing"
    assert "strategy_today" in msgs.calls[0]["messages"][0]["content"] and "Swing only" in msgs.calls[0]["messages"][0]["content"]


@pytest.mark.asyncio
async def test_defensive_caps_the_new_trades_in_the_plan(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    names = [f"S{i}" for i in range(7)]
    picks = [{"symbol": s, "side": "buy", "style": "swing", "setup": "trend", "conviction": 80, "close": D("50"), "atr_pct": D("3"), "change_pct": D("1"),
              "news_lean": "neutral", "plan": {"stop": "48", "target": "54"}, "why": ["x"], "against": [], "news": []} for s in names]
    plan = {"summary": "s", "closes": [], "trades": [{"symbol": s, "side": "long", "style": "swing", "stop": 48, "target": 54, "reason": "r"} for s in names]}
    ap, _ = build(tmp_path, plan, picks=picks)
    ap._strategy = lambda day: "defensive"
    out = await ap.plan()
    assert len(out["trades"]) == 4


def test_the_feedback_endpoint_lists_only_what_belongs_to_the_strategy_and_removes_an_item(demo_client):
    c = demo_client.app.state.container
    c.feedback.add("orb", "2026-11-17", "learning", "Shorts did best.")
    c.feedback.add("defensive", "2026-11-17", "learning", "Size down on gap days.")
    # notes from before feedback was filed by strategy: placed by the day they are about, here the default strategy
    c.learning.add_note("Post-mortem 2026-11-16, what we learned: Small shorts all ended green.", None, "postmortem")
    c.learning.add_note("Post-mortem 2026-11-16, suggested change (losses, low confidence): Skip breaks against the bet. Evidence: 3 trades.", None, "postmortem")
    c.learning.add_note("Never chase the first candle", None, "chat")  # a personal note, not feedback for any strategy
    c.learning.add_note("Autopilot 2026-11-17: routine decision log", None, "autopilot")
    orb = demo_client.get("/api/autopilot/feedback?strategy=orb").json()["items"]
    assert {i["text"] for i in orb} == {"Shorts did best.", "Small shorts all ended green.", "Skip breaks against the bet. Evidence: 3 trades."}
    assert {i["kind"] for i in orb} == {"learning", "suggestion"} and not any(i["general"] for i in orb)
    assert [i["text"] for i in demo_client.get("/api/autopilot/feedback?strategy=defensive").json()["items"]] == ["Size down on gap days."]
    assert demo_client.get("/api/autopilot/feedback?strategy=nope").status_code == 404
    first = next(i for i in orb if i["id"].startswith("f:"))
    assert demo_client.delete(f"/api/autopilot/feedback/{first['id']}").status_code == 200
    assert "Shorts did best." not in [i["text"] for i in demo_client.get("/api/autopilot/feedback?strategy=orb").json()["items"]]


def test_describe_limits_the_record_to_the_span_asked(book):
    today = date(2026, 11, 17)
    at = lambda back: datetime(2026, 11, 17, 18, tzinfo=timezone.utc) - timedelta(days=back)
    rows = [{"id": 1, "pnl": D("10"), "r_multiple": D("1"), "closed_at": at(0)}, {"id": 2, "pnl": D("-5"), "r_multiple": D("-1"), "closed_at": at(3)},
            {"id": 3, "pnl": D("7"), "r_multiple": D("1"), "closed_at": at(20)}]
    net = lambda span: next(c for c in describe(book, rows, [], today, span)["strategies"] if c["id"] == "orb")["stats"]["trades"]
    assert (net("today"), net("week"), net("month"), net("all")) == (1, 2, 3, 3)
