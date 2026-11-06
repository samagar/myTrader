from decimal import Decimal as D

import pytest

from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from mytrader.engine.signals import Signal


def first(client, **match):
    signals = client.get("/api/signals").json()
    return next(s for s in signals if all(s[k] == v for k, v in match.items()))


def test_demo_has_long_short_and_swing_signals(demo_client):
    signals = demo_client.get("/api/signals").json()
    assert {s["side"] for s in signals} == {"long", "short"}
    assert {s["style"] for s in signals} == {"intraday", "swing"}


def test_signal_money_is_string(demo_client):
    s = demo_client.get("/api/signals").json()[0]
    assert isinstance(s["stop"], str) and isinstance(s["reward_risk"], str)


def test_signals_filter_by_state(demo_client):
    assert all(s["state"] == "open" for s in demo_client.get("/api/signals?state=open").json())
    assert demo_client.get("/api/signals?state=bad").status_code == 422


def test_action_records_and_returns_the_signal(demo_client):
    s = first(demo_client, side="long")
    r = demo_client.post(f"/api/signals/{s['id']}/action", json={"action": "taken"})
    assert r.status_code == 200 and r.json()["action"] == "taken"
    assert demo_client.get("/api/guard").json()["trades_today"] == 1


def test_action_rejects_unknown_value(demo_client):
    s = first(demo_client, side="long")
    assert demo_client.post(f"/api/signals/{s['id']}/action", json={"action": "buy"}).status_code == 422


def test_action_on_a_missing_signal_is_404(demo_client):
    assert demo_client.post("/api/signals/999/action", json={"action": "taken"}).status_code == 404


def test_action_on_expired_signal_is_409(demo_client):
    s = first(demo_client, side="long")
    container = demo_client.app.state.container
    from datetime import timedelta

    container.signals.expire(container.clock() + timedelta(days=30))
    assert demo_client.post(f"/api/signals/{s['id']}/action", json={"action": "taken"}).status_code == 409


def test_writes_need_a_local_origin(demo_client):
    s = first(demo_client, side="long")
    r = demo_client.post(f"/api/signals/{s['id']}/action", json={"action": "taken"},
                         headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_bars_for_a_signal(demo_client):
    s = first(demo_client, side="long")
    bars = demo_client.get(f"/api/signals/{s['id']}/bars").json()
    assert len(bars) > 10 and isinstance(bars[0]["close"], str)


def test_bars_for_a_missing_signal_is_404(demo_client):
    assert demo_client.get("/api/signals/999/bars").status_code == 404


def test_guard_shape(demo_client):
    g = demo_client.get("/api/guard").json()
    assert g["state"] in ("open", "a_plus_only", "paused", "unknown") and g["max_trades"] == 5


def test_in_play_shape(demo_client):
    rows = demo_client.get("/api/in-play").json()
    assert rows and {"symbol", "change_pct", "rvol"} <= set(rows[0])


def test_record_has_engine_you_and_setups(demo_client):
    r = demo_client.get("/api/record").json()
    assert {"engine", "you", "setups", "paused"} <= set(r)
    assert r["setups"]["orb_long"]["live"] in (True, False)


def test_on_demand_opinion_without_a_key_is_null(demo_client):
    s = first(demo_client, side="short")
    r = demo_client.post(f"/api/signals/{s['id']}/opinion")
    assert r.status_code == 200 and r.json()["opinion"] is None


def test_ws_sends_signals_on_connect(demo_client):
    with demo_client.websocket_connect("/ws") as ws:
        kinds = {ws.receive_json()["type"] for _ in range(7)}
    assert {"signals", "guard", "in_play"} <= kinds


def test_paper_mode_can_be_switched(demo_client):
    r = demo_client.patch("/api/settings", json={"signals": {"paper_mode": False}})
    assert r.status_code == 200 and r.json()["signals"]["paper_mode"] is False
