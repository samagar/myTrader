from datetime import datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.autopilot_rules import DEFAULTS
from mytrader.engine.autopilot_strategy import CUSTOM_PREFIX, STRATEGIES, CustomStrategies, StrategyBook, styles_for, tighten, validate_draft
from mytrader.engine.strategy_review import StrategyReviewer, clean_review, review_text
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from tests.test_autopilot import build, now

NOW = datetime(2026, 11, 17, 15, 0, tzinfo=timezone.utc)
DRAFT = {"name": "Quiet swings", "description": "Only swing trades in strong sectors, small size, never more than three a day.",
         "styles": ["swing"], "risk_factor": "0.5", "max_new_trades": 3, "max_position_pct": 15}


@pytest.fixture(autouse=True)
def clean_registry():
    yield
    for k in [k for k in STRATEGIES if k.startswith(CUSTOM_PREFIX)]:
        del STRATEGIES[k]


@pytest.fixture
def custom(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/c.db")
    Base.metadata.create_all(e)
    return CustomStrategies(e, lambda: NOW), StrategyBook(e, lambda: NOW)


def test_a_saved_strategy_joins_the_list_and_only_holds_autopilot_back(custom):
    store, book = custom
    sid = store.create(DRAFT, "Clear and testable.")
    assert sid == "custom-1" and STRATEGIES[sid]["name"] == "Quiet swings" and STRATEGIES[sid]["custom"] is True
    assert styles_for(sid) == {"swing"}
    out = tighten(dict(DEFAULTS), sid)
    assert out["risk_pct"] == max(D("0.25"), DEFAULTS["risk_pct"] * D("0.5")) and out["max_new_trades"] == 3 and out["max_position_pct"] == 15
    book.set("default", sid)  # it can be scheduled like the built-in ones
    assert book.for_day(NOW.date()) == sid


def test_deleting_it_sends_days_scheduled_for_it_back_to_the_default(custom):
    store, book = custom
    sid = store.create(DRAFT, "ok")
    book.set("default", sid)
    assert store.delete(sid) is True and sid not in STRATEGIES
    assert book.for_day(NOW.date()) == "orb"
    assert store.delete("orb") is False  # a built-in cannot be removed


def test_a_draft_that_would_loosen_the_rules_or_is_unfinished_is_refused():
    for bad in ({"name": "x"}, {**DRAFT, "description": "too short"}, {**DRAFT, "styles": []}, {**DRAFT, "risk_factor": "2"},
                {**DRAFT, "max_new_trades": 50}, {**DRAFT, "max_position_pct": 80}):
        with pytest.raises(ValueError):
            validate_draft(bad)
    assert validate_draft({**DRAFT, "max_new_trades": "", "max_position_pct": None})["max_new_trades"] is None


def test_a_name_already_taken_is_refused(custom):
    store, _ = custom
    store.create(DRAFT, "ok")
    with pytest.raises(ValueError):
        store.create(DRAFT, "ok")
    with pytest.raises(ValueError):
        store.create({**DRAFT, "name": "Defensive"}, "ok")


def test_the_review_is_cleaned_and_read_as_one_paragraph():
    r = clean_review({"verdict": "bogus", "summary": " Clear   idea. ", "concerns": ["a", "b", "c", "d"], "suggestions": ["x"]})
    assert r["verdict"] == "adjust" and r["summary"] == "Clear idea." and len(r["concerns"]) == 3
    assert review_text(r) == "Clear idea. Concerns: a. b. c. Suggestions: x."


@pytest.mark.asyncio
async def test_sonnet_reviews_the_draft_and_nothing_is_saved():
    seen = []

    class Messages:
        async def create(self, **kw):
            seen.append(kw)
            block = SimpleNamespace(type="tool_use", name="submit_strategy_review", input={"verdict": "ok", "summary": "Workable.", "concerns": [], "suggestions": []})
            return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=500, output_tokens=100))

    out = await StrategyReviewer(SimpleNamespace(messages=Messages()), None).review(validate_draft(DRAFT))
    assert out["verdict"] == "ok" and len(seen) == 1 and "Quiet swings" in seen[0]["messages"][0]["content"]
    assert StrategyReviewer(None, None).unavailable()


def test_the_endpoints_refuse_a_review_without_a_key_then_save_list_and_remove(demo_client):
    r = demo_client.post("/api/autopilot/strategies/review", json=DRAFT)
    assert r.status_code == 409 and "Anthropic" in r.json()["detail"]
    assert demo_client.post("/api/autopilot/strategies/review", json={**DRAFT, "name": "x"}).status_code == 422
    saved = demo_client.post("/api/autopilot/strategies", json={**DRAFT, "review": "Clear and testable."})
    assert saved.status_code == 200 and saved.json()["id"] == "custom-1"
    mine = [s for s in saved.json()["strategies"] if s["custom"]]
    assert [s["name"] for s in mine] == ["Quiet swings"] and mine[0]["review"] == "Clear and testable." and mine[0]["styles"] == ["swing"]
    gone = demo_client.delete("/api/autopilot/strategies/custom-1")
    assert gone.status_code == 200 and not any(s["custom"] for s in gone.json()["strategies"])
    assert demo_client.delete("/api/autopilot/strategies/orb").status_code == 404


# --- your real limits as ceilings for the practice accounts ---------------------------------------

from mytrader.engine.autopilot_strategy import tighten  # noqa: E402


@pytest.mark.asyncio
async def test_real_limits_cap_risk_and_trades_and_stop_new_trades_after_a_loss(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap, _ = build(tmp_path, DRAFT_PLAN)
    ap._limits = lambda: {"risk_pct": D("0.5"), "max_new_trades": 5, "loss_pct": D("1"), "goal_pct": D("2")}
    r = ap._r()
    assert r["risk_pct"] == D("0.5") and r["max_new_trades"] == 5  # the rule book said 1% and 8
    assert ap.day_gate() is None
    row = ap.book.open_trade("AAA", "long", "swing", D("50"), D("48"), D("54"), "morning", None, qty=100)
    ap.book.close_trade(row["id"], D("40"))  # -$1,000 of $20,000: past the 1% limit
    assert ap.day_gate() == "loss"
    with pytest.raises(ValueError, match="loss limit"):
        await ap.run_now("orb")


@pytest.mark.asyncio
async def test_reaching_the_goal_also_stops_new_trades_to_lock_the_day_in(tmp_path):
    now["t"] = datetime(2026, 11, 12, 14, 20, tzinfo=timezone.utc)
    ap, _ = build(tmp_path, DRAFT_PLAN)
    ap._limits = lambda: {"risk_pct": D("0.5"), "max_new_trades": 5, "loss_pct": D("1"), "goal_pct": D("2")}
    row = ap.book.open_trade("AAA", "long", "swing", D("50"), D("48"), D("60"), "morning", None, qty=100)
    ap.book.close_trade(row["id"], D("60"))  # +$1,000 of $20,000 is 5%
    assert ap.day_gate() == "goal"


DRAFT_PLAN = {"summary": "x", "closes": [], "trades": [{"symbol": "AAA", "side": "long", "style": "swing", "stop": 48, "target": 54, "reason": "y"}]}


def test_a_dollar_limit_becomes_the_same_share_of_a_day_accounts_value(demo_client):
    import time
    c = demo_client.app.state.container
    c.settings.risk.daily_loss_limit_usd, c.settings.goals.daily_usd = D("30"), D("60")
    c._day_cache = (time.monotonic(), (D("-10"), D("3000")))
    lim = c.practice_limits()
    assert lim["loss_pct"] == D("1") and lim["goal_pct"] == D("2") and lim["max_new_trades"] == c.settings.signals.max_trades_per_day
