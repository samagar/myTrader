from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.autopilot_strategy import RunBook
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from tests.test_autopilot import PLAN, _pick, build, now

DAY_PLAN = {"summary": "One swing, one day trade.", "closes": [{"symbol": "AAA", "reason": "ignored on a run"}], "trades": [
    {"symbol": "AAA", "side": "long", "style": "swing", "stop": 48, "target": 54, "reason": "Trend with volume."},
    {"symbol": "BBB", "side": "short", "style": "day", "stop": 21, "target": 18, "reason": "Gap down, fading."}]}


@pytest.mark.asyncio
async def test_run_now_places_every_trade_at_live_prices_and_summarizes_the_orders(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)  # before the open: a day trade would normally wait
    ap, msgs = build(tmp_path, DAY_PLAN)
    run = await ap.run_now("orb")
    assert [(o["symbol"], o["style"]) for o in run["orders"]] == [("AAA", "swing"), ("BBB", "day")]
    a = run["orders"][0]
    assert a["entry"] == "50" and a["qty"] == 100 and a["cost"] == "5000.00" and a["risk"] == "200.00"  # 1% of 20,000 over a $2 stop
    assert run["totals"]["placed"] == 2 and run["totals"]["skipped"] == 0 and run["summary"] == "One swing, one day trade."
    assert D(run["totals"]["cash_after"]) < D("20000") and run["strategy_name"] == "Opening range plus trend"
    assert ap.days() == []  # a run keeps no day record, so the scheduled Autopilot day is untouched
    assert "Run now" in msgs.calls[0]["messages"][0]["content"]
    assert len(ap.book.view({})["open"]) == 2  # closes were not acted on


@pytest.mark.asyncio
async def test_a_strategy_limits_the_run_and_the_choice_does_not_stick(tmp_path):
    ap, _ = build(tmp_path, DAY_PLAN)
    swing = await ap.run_now("swing")
    assert [o["symbol"] for o in swing["orders"]] == ["AAA"]  # day trades are not part of Swing only
    assert ap.strategy_id() == "orb"  # back to the schedule's choice


@pytest.mark.asyncio
async def test_defensive_halves_the_size(tmp_path):
    ap, _ = build(tmp_path, {**DAY_PLAN, "trades": DAY_PLAN["trades"][:1]})
    run = await ap.run_now("defensive")
    assert run["orders"][0]["qty"] == 50 and run["orders"][0]["risk"] == "100.00"


@pytest.mark.asyncio
async def test_a_trade_that_cannot_be_placed_is_listed_with_why(tmp_path):
    ap, _ = build(tmp_path, DAY_PLAN, prices={"AAA": D("50")})  # no price for BBB
    run = await ap.run_now("orb")
    assert [o["symbol"] for o in run["orders"]] == ["AAA"] and run["skipped"][0]["symbol"] == "BBB" and "live price" in run["skipped"][0]["note"]
    again = await ap.run_now("orb")  # AAA is already open: refused, not doubled
    assert not again["orders"] and any("already" in s["note"] for s in again["skipped"])


@pytest.mark.asyncio
async def test_a_run_needs_a_key_and_some_ideas(tmp_path):
    ap, _ = build(tmp_path, DAY_PLAN, key=False)
    with pytest.raises(ValueError, match="Anthropic"):
        await ap.run_now("orb")
    (tmp_path / "b").mkdir()
    ap, _ = build(tmp_path / "b", DAY_PLAN, picks=[])
    with pytest.raises(ValueError, match="no ideas"):
        await ap.run_now("orb")
    with pytest.raises(ValueError, match="No such strategy"):
        await ap.run_now("nope")


def test_runs_are_kept_newest_first_per_strategy(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/r.db")
    Base.metadata.create_all(e)
    book = RunBook(e)
    at = datetime(2026, 11, 12, 15, 0, tzinfo=timezone.utc)
    book.add({"strategy": "orb", "ran_at": at, "summary": "first", "orders": [], "skipped": [], "totals": {}})
    book.add({"strategy": "swing", "ran_at": at, "summary": "other", "orders": [], "skipped": [], "totals": {}})
    second = book.add({"strategy": "orb", "ran_at": at, "summary": "second", "orders": [], "skipped": [], "totals": {}})
    assert [r["summary"] for r in book.recent("orb")] == ["second", "first"] and second["id"] == 3


def test_the_run_endpoint_explains_a_missing_key_and_lists_runs(demo_client):
    r = demo_client.post("/api/autopilot/strategies/orb/run")
    assert r.status_code == 409 and "Anthropic" in r.json()["detail"]
    assert demo_client.get("/api/autopilot/strategies/orb/runs").json() == []
