import webbrowser
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest
import yaml
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mytrader import __main__ as entry
from mytrader.api.app import create_app
from mytrader.api.ws import origin_allowed
from mytrader.config import load_settings
from mytrader.container import Container
from mytrader.providers.base import AuthExpired

THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
EVIL = {"origin": "https://evil.example"}
LOCAL = {"origin": "http://localhost:5173"}


@pytest.fixture
def config_path(tmp_path):
    return tmp_path / "config.yaml"


@pytest.fixture
def container(config_path):
    return Container.demo(
        load_settings(None), clock=lambda: THU_10AM_ET, channels=[], config_path=config_path
    )


@pytest.fixture
def demo_client(container):
    with TestClient(create_app(container.settings, container)) as client:
        yield client


@pytest.fixture
def idle_client(container):
    """No lifespan, so nothing has synced."""
    return TestClient(create_app(container.settings, container))


# --- from the brief ----------------------------------------------------------------------


def test_portfolio_money_is_string(demo_client):
    assert isinstance(demo_client.get("/api/portfolio").json()["equity"], str)

def test_settings_patch_persists(demo_client):
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}})
    assert demo_client.get("/api/settings").json()["goals"]["daily_pct"] == "1.5"

def test_settings_patch_rejects_negative_goal(demo_client):
    assert demo_client.patch("/api/settings", json={"goals": {"daily_pct": "-1"}}).status_code == 422

def test_ws_sends_state_on_connect(demo_client):
    with demo_client.websocket_connect("/ws") as ws:
        assert {ws.receive_json()["type"] for _ in range(4)} == {"portfolio", "goals", "regime", "status"}

def test_default_host_is_localhost():
    assert load_settings(None).server.host == "127.0.0.1"


# --- reads -------------------------------------------------------------------------------


def test_unknown_is_null_not_zero(idle_client):
    body = idle_client.get("/api/portfolio").json()
    assert body["equity"] is None and body["day_pnl"] is None
    goals = idle_client.get("/api/goals").json()
    assert goals["today"]["actual_usd"] is None


def test_regime_is_null_before_the_first_reading(idle_client):
    assert idle_client.get("/api/regime").json() is None


def test_positions_keep_quantities_as_strings(demo_client):
    position = demo_client.get("/api/portfolio").json()["positions"][0]
    assert isinstance(position["qty"], str)
    assert isinstance(position["price"], str)
    assert isinstance(position["day_pnl"], str)


def test_goals_shape(demo_client):
    body = demo_client.get("/api/goals").json()
    assert {"today", "week", "month"} <= body.keys()
    assert isinstance(body["today"]["target_pct"], str)
    assert isinstance(body["month"]["actual_pct"], str)
    assert body["calendar"][0]["day"] == "2026-11-02"


def test_day_pnl_agrees_across_endpoints(demo_client):
    portfolio = demo_client.get("/api/portfolio").json()
    goals = demo_client.get("/api/goals").json()
    assert D(portfolio["day_pnl"]) == D(goals["today"]["actual_usd"])


def test_regime_endpoint(demo_client):
    body = demo_client.get("/api/regime").json()
    assert body["label"] == "Trend up"
    assert isinstance(body["vix"], str)


def test_status_endpoint(demo_client):
    body = demo_client.get("/api/status").json()
    assert body["sources"]["robinhood"]["state"] == "live"
    assert body["sources"]["alpaca"]["state"] == "live"
    assert body["jobs"]["sync"]["error"] is None
    assert body["market_open"] is True
    assert body["robinhood_paused"] is False
    assert body["demo"] is True


def test_ai_usage_endpoint(demo_client, container):
    container.settings.ai.prices = {}
    body = demo_client.get("/api/ai/usage").json()
    assert body["month"] == "0"
    assert body["budget_usd"] == "20"
    assert body["can_spend"] == "ok"


# --- settings ----------------------------------------------------------------------------


def test_settings_reply_has_no_secrets(demo_client, container):
    container.settings.alpaca_api_secret = "shh"
    container.settings.ntfy_topic = "topic-shh"
    response = demo_client.get("/api/settings")
    assert "shh" not in response.text
    assert "database_url" not in response.json()


def test_patch_writes_config_yaml(demo_client, config_path):
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}})
    assert load_settings(config_path).goals.daily_pct == D("1.5")


def test_patch_keeps_what_is_already_in_the_file(demo_client, config_path):
    config_path.write_text("goals:\n  weekly_pct: 7\nmarket:\n  history_feed: iex\n")
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}})
    saved = load_settings(config_path)
    assert saved.goals.weekly_pct == D("7")
    assert saved.goals.daily_pct == D("1.5")
    assert saved.market.history_feed == "iex"


def test_patch_leaves_no_temp_files(demo_client, config_path):
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}})
    assert [p.name for p in config_path.parent.iterdir()] == ["config.yaml"]


def test_failed_write_keeps_file_and_memory(demo_client, container, config_path, monkeypatch):
    from mytrader import config

    config_path.write_text("goals:\n  daily_pct: 3\n")

    def full_disk(*args):
        raise OSError("disk full")

    monkeypatch.setattr(config.os, "replace", full_disk)
    client = TestClient(demo_client.app, raise_server_exceptions=False)
    assert client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}}).status_code == 500
    assert config_path.read_text() == "goals:\n  daily_pct: 3\n"
    assert container.settings.goals.daily_pct == D("2")
    assert [p.name for p in config_path.parent.iterdir()] == ["config.yaml"]


@pytest.mark.parametrize("body", [
    {"goals": {"daily_pct": "0"}},
    {"goals": {"daily_pct": "abc"}},
    {"goals": {"daily_pct": None}},
    {"goals": {"nonsense": "1"}},
    {"goals": "1"},
    {"alerts": {"quiet_start": "25:00"}},
    {"risk": {"daily_loss_limit_pct": "-1"}},
    {"unknown_section": {}},
    {"server": {"host": "0.0.0.0"}},
    {"database_url": "sqlite:///elsewhere.db"},
    ["goals"],
])
def test_bad_patches_change_nothing(demo_client, config_path, container, body):
    assert demo_client.patch("/api/settings", json=body).status_code == 422
    assert not config_path.exists()
    assert container.settings.goals.daily_pct == D("2")


def test_one_bad_field_rejects_the_whole_patch(demo_client, container):
    body = {"goals": {"weekly_pct": "5"}, "risk": {"daily_loss_limit_pct": "-1"}}
    assert demo_client.patch("/api/settings", json=body).status_code == 422
    assert container.settings.goals.weekly_pct == D("10")


@pytest.mark.parametrize("body", [
    {"alpaca_api_key": "SECRET-VALUE"},
    {"ALPACA_API_SECRET": "SECRET-VALUE"},
    {"ntfy_topic": "SECRET-VALUE"},
    {"goals": {"alpaca_api_key": "SECRET-VALUE"}},
])
def test_secrets_are_refused_and_not_echoed(demo_client, config_path, body):
    response = demo_client.patch("/api/settings", json=body)
    assert response.status_code == 422
    assert "SECRET-VALUE" not in response.text
    assert not config_path.exists()


def test_malformed_json_is_rejected(demo_client):
    response = demo_client.patch(
        "/api/settings", content=b"{", headers={"content-type": "application/json"}
    )
    assert response.status_code == 422


def test_goal_change_applies_without_restart(demo_client):
    demo_client.patch("/api/settings", json={"goals": {"daily_pct": "4", "weekly_pct": "9"}})
    goals = demo_client.get("/api/goals").json()
    assert goals["today"]["target_pct"] == "4"
    assert goals["week"]["target_pct"] == "9"


def test_risk_change_applies_without_restart(demo_client, container):
    demo_client.patch("/api/settings", json={"risk": {"pdt_warn_equity": "99999"}})
    assert demo_client.get("/api/goals").json()["pdt_warning"] is True


def test_alert_change_reaches_the_dispatcher(demo_client, container):
    demo_client.patch("/api/settings", json={"alerts": {"max_per_hour": 2, "quiet_start": "20:00"}})
    assert container.dispatcher.cfg.max_per_hour == 2
    assert container.dispatcher.cfg.quiet_start == "20:00"


def test_alert_null_clears_a_value(demo_client, container):
    demo_client.patch("/api/settings", json={"alerts": {"quiet_start": "20:00"}})
    demo_client.patch("/api/settings", json={"alerts": {"quiet_start": None}})
    assert container.dispatcher.cfg.quiet_start is None


def test_patch_pushes_goals_to_sockets(demo_client):
    with demo_client.websocket_connect("/ws") as ws:
        for _ in range(4):
            ws.receive_json()
        demo_client.patch("/api/settings", json={"goals": {"daily_pct": "4"}})
        for _ in range(50):  # stream ticks may arrive first
            message = ws.receive_json()
            if message["type"] == "goals" and message["data"]["today"]["target_pct"] == "4":
                break
        else:
            pytest.fail("no goals update")


# --- reconnect ---------------------------------------------------------------------------


def test_reconnect_returns_the_command_and_opens_nothing(demo_client, container, monkeypatch):
    def no_browser(*args, **kwargs):
        raise AssertionError("the server opened a browser")

    monkeypatch.setattr(webbrowser, "open", no_browser)
    container.auth_paused = True
    response = demo_client.post("/api/robinhood/reconnect")
    assert response.status_code == 200
    assert response.json()["command"] == "python -m mytrader.robinhood_login"
    assert container.auth_paused is False


def test_expired_auth_shows_in_status(demo_client, container):
    container.portfolio_provider.fail_with(AuthExpired("sign in"))
    demo_client.portal.call(container.tick)
    body = demo_client.get("/api/status").json()
    assert body["robinhood_paused"] is True
    assert body["sources"]["robinhood"]["state"] == "reauth"
    assert D(demo_client.get("/api/portfolio").json()["equity"]) > 0  # last good numbers stay


# --- origin checks -----------------------------------------------------------------------


@pytest.mark.parametrize("origin, allowed", [
    (None, True),
    ("http://localhost:5173", True),
    ("http://127.0.0.1:8000", True),
    ("https://localhost", True),
    ("http://LOCALHOST:5173", True),
    ("https://evil.example", False),
    ("http://localhost.evil.example", False),
    ("http://127.0.0.1.evil.example", False),
    ("http://evil.example#localhost", False),
    ("http://localhost@evil.example", False),
    ("null", False),
    ("file://", False),
    ("", False),
    ("http://[bad", False),
])
def test_origin_rule(origin, allowed):
    assert origin_allowed(origin) is allowed


def test_ws_refuses_another_site(demo_client):
    with pytest.raises(WebSocketDisconnect):
        with demo_client.websocket_connect("/ws", headers=EVIL):
            pass


def test_ws_accepts_the_vite_origin(demo_client):
    with demo_client.websocket_connect("/ws", headers=LOCAL) as ws:
        assert ws.receive_json()["type"] == "portfolio"


def test_patch_refuses_another_site(demo_client, config_path, container):
    response = demo_client.patch("/api/settings", json={"goals": {"daily_pct": "9"}}, headers=EVIL)
    assert response.status_code == 403
    assert not config_path.exists()
    assert container.settings.goals.daily_pct == D("2")


def test_post_refuses_another_site(demo_client, container):
    container.auth_paused = True
    assert demo_client.post("/api/robinhood/reconnect", headers=EVIL).status_code == 403
    assert container.auth_paused is True


def test_writes_from_localhost_pass(demo_client):
    response = demo_client.patch("/api/settings", json={"goals": {"daily_pct": "3"}}, headers=LOCAL)
    assert response.status_code == 200


# --- live messages -----------------------------------------------------------------------


def test_ws_gets_later_updates(demo_client, container):
    with demo_client.websocket_connect("/ws") as ws:
        for _ in range(4):
            ws.receive_json()
        demo_client.portal.call(container.refresh_regime)
        for _ in range(50):
            if ws.receive_json()["type"] == "regime":
                break
        else:
            pytest.fail("no regime update")


def test_ws_messages_use_the_shared_serializer(demo_client):
    with demo_client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
    assert first["type"] == "portfolio"
    assert isinstance(first["data"]["equity"], str)


def test_closed_socket_leaves_the_hub(demo_client, container):
    with demo_client.websocket_connect("/ws") as ws:
        for _ in range(4):
            ws.receive_json()
    for _ in range(100):
        if not container.hub.clients:
            break
        demo_client.portal.call(container.publish, "status")
    assert container.hub.clients == set()


def test_app_stops_cleanly(container):
    with TestClient(create_app(container.settings, container)):
        pass
    assert container.stream.state == "stopped"


# --- entry point -------------------------------------------------------------------------


@pytest.fixture
def served(monkeypatch):
    runs = []
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: runs.append((app, kw)))
    return runs


def test_main_serves_demo_on_configured_address(served):
    assert entry.main(["--demo"]) == 0
    app, kwargs = served[0]
    assert kwargs == {"host": "127.0.0.1", "port": 8000}
    assert app.state.container.demo is True


def test_main_real_is_the_default(served, monkeypatch):
    built = []
    monkeypatch.setattr(entry.Container, "real", lambda settings: built.append(settings) or
                        Container.demo(settings))
    assert entry.main([]) == 0
    assert len(built) == 1


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::", "example.com", ""])
def test_main_refuses_a_public_host(served, tmp_path, monkeypatch, capsys, host):
    from mytrader import config

    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump({"server": {"host": host}}))
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", path)
    assert entry.main(["--demo"]) != 0
    assert served == []
    assert "loopback" in capsys.readouterr().err


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.2"])
def test_loopback_hosts(host):
    assert entry.is_loopback(host) is True


def test_demo_does_not_read_the_env_file(served, tmp_path, monkeypatch):
    from mytrader import config

    env = tmp_path / "x.env"
    env.write_text("NTFY_TOPIC=real-topic\n")
    monkeypatch.setattr(config, "ENV_FILE", env)
    entry.main(["--demo"])
    assert served[0][0].state.container.settings.ntfy_topic == ""


def test_demo_does_not_write_the_real_config(tmp_path, monkeypatch):
    from mytrader import config

    real = tmp_path / "real.yaml"
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", real)
    container = Container.demo(clock=lambda: THU_10AM_ET)
    container.update_settings({"goals": {"daily_pct": "1.5"}})
    assert not real.exists()
    assert container.settings.goals.daily_pct == D("1.5")
