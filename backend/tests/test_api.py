import asyncio
import time
import webbrowser
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest
import yaml
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from mytrader import __main__ as entry
from mytrader.api.app import create_app
from mytrader.api.ws import Hub, origin_allowed
from mytrader.config import load_settings
from mytrader.container import Container
from mytrader.providers.base import AuthExpired
from mytrader.providers.robinhood_auth import LOGIN_COMMAND
from tests.conftest import LocalClient

THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
SAT_NOON_ET = datetime(2026, 11, 7, 17, 0, tzinfo=timezone.utc)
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
    with LocalClient(create_app(container.settings, container)) as client:
        yield client


@pytest.fixture
def idle_client(container):
    """No lifespan, so nothing has synced."""
    return LocalClient(create_app(container.settings, container))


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
    client = LocalClient(demo_client.app, raise_server_exceptions=False)
    assert client.patch("/api/settings", json={"goals": {"daily_pct": "1.5"}}).status_code == 500
    assert config_path.read_text() == "goals:\n  daily_pct: 3\n"
    assert container.settings.goals.daily_pct == D("2")
    assert [p.name for p in config_path.parent.iterdir()] == ["config.yaml"]


@pytest.mark.parametrize("body", [
    {"ai": {"monthly_budget_usd": "-1"}},
    {"ai": {"warn_pct": 0}},
    {"ai": {"warn_pct": -5}},
    {"ai": {"warn_pct": 100}},
    {"ai": {"pause_pct": 80}},
    {"ai": {"pause_pct": 70}},
    {"ai": {"pause_pct": 101}},
    {"ai": {"warn_pct": 90, "pause_pct": 50}},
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


@pytest.mark.parametrize("body", [
    {"ai": {"monthly_budget_usd": "0"}},
    {"ai": {"warn_pct": 1, "pause_pct": 2}},
    {"ai": {"warn_pct": 99, "pause_pct": 100}},
])
def test_ai_values_at_the_bounds_pass(demo_client, body):
    assert demo_client.patch("/api/settings", json=body).status_code == 200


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
    assert response.json()["command"] == LOGIN_COMMAND
    assert container.auth_paused is False


def wait_until(check):
    for _ in range(200):
        if check():
            return
        time.sleep(0.01)
    pytest.fail("the background sync did not finish")


@pytest.fixture
def closed_client(config_path):
    container = Container.demo(
        load_settings(None), clock=lambda: SAT_NOON_ET, channels=[], config_path=config_path
    )
    with LocalClient(create_app(container.settings, container)) as client:
        yield client, container


def test_signed_in_syncs_while_the_market_is_closed(closed_client):
    client, container = closed_client
    provider = container.portfolio_provider
    provider.fail_with(AuthExpired("sign in"))
    client.portal.call(container.tick)
    assert client.get("/api/status").json()["market_open"] is False
    assert client.get("/api/status").json()["robinhood_paused"] is True
    provider.fail_with(None)
    calls = provider.sync_calls
    assert client.post("/api/robinhood/reconnect").status_code == 200
    wait_until(lambda: client.get("/api/status").json()["sources"]["robinhood"]["state"] == "live")
    assert provider.sync_calls == calls + 1
    assert client.get("/api/status").json()["robinhood_paused"] is False


def test_signed_in_replies_before_the_sync_finishes(closed_client, monkeypatch):
    client, container = closed_client
    provider = container.portfolio_provider
    gate = client.portal.call(asyncio.Event)
    read = provider.get_accounts
    entered = []

    async def slow():
        entered.append(True)
        await gate.wait()
        return await read()

    monkeypatch.setattr(provider, "get_accounts", slow)
    assert client.post("/api/robinhood/reconnect").status_code == 200  # the gate is still shut
    wait_until(lambda: entered)
    assert client.portal.call(container._job_lock.locked)  # the sync holds the existing lock
    client.portal.call(gate.set)
    wait_until(lambda: not client.portal.call(container._job_lock.locked))


def test_signed_in_before_finishing_sign_in_pauses_again(closed_client):
    client, container = closed_client
    container.portfolio_provider.fail_with(AuthExpired("sign in"))
    client.portal.call(container.tick)
    assert client.post("/api/robinhood/reconnect").status_code == 200
    wait_until(lambda: client.get("/api/status").json()["robinhood_paused"] is True)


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
    with LocalClient(create_app(container.settings, container)):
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


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "::", "::1", "127.0.0.2", "example.com", ""])
def test_main_refuses_a_public_host(served, tmp_path, monkeypatch, capsys, host):
    from mytrader import config

    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump({"server": {"host": host}}))
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", path)
    assert entry.main(["--demo"]) != 0
    assert served == []
    assert "loopback" in capsys.readouterr().err


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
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


# --- Host check: DNS rebinding -----------------------------------------------------------


GET_PATHS = [
    "/api/health", "/api/portfolio", "/api/goals", "/api/regime", "/api/status", "/api/ai/usage",
    "/api/settings", "/api/equity-history", "/docs", "/redoc", "/openapi.json",
]


@pytest.mark.parametrize("path", GET_PATHS)
@pytest.mark.parametrize("host", ["evil.example:8000", "evil.example", "localhost.evil.example",
                                  "127.0.0.1.evil.example", "sub.localhost"])
def test_other_hosts_get_nothing(demo_client, path, host):
    response = demo_client.get(path, headers={"host": host})
    assert response.status_code == 400
    assert "equity" not in response.text


@pytest.mark.parametrize("path", GET_PATHS)
@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "localhost", "127.0.0.1"])
def test_local_hosts_pass(demo_client, path, host):
    assert demo_client.get(path, headers={"host": host}).status_code == 200


def test_ws_refuses_another_host(demo_client):
    with pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)):
        with demo_client.websocket_connect("/ws", headers={"host": "evil.example:8000"}):
            pass


def test_write_refuses_another_host(demo_client, container):
    body = {"goals": {"daily_pct": "9"}}
    headers = {"host": "evil.example:8000"}
    assert demo_client.patch("/api/settings", json=body, headers=headers).status_code == 400
    assert container.settings.goals.daily_pct == D("2")


@pytest.mark.parametrize("with_container", [True, False])
def test_allowed_hosts_are_exact_with_no_wildcard(container, with_container):
    app = create_app(container.settings, container if with_container else None)
    found = [m for m in app.user_middleware if m.cls is TrustedHostMiddleware]
    assert len(found) == 1
    assert found[0].kwargs["allowed_hosts"] == ["127.0.0.1", "localhost"]
    assert found[0].kwargs["www_redirect"] is False


def test_host_check_is_on_without_a_container():
    client = LocalClient(create_app(load_settings(None)))
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


# --- account numbers ---------------------------------------------------------------------


REAL_ACCOUNT = "5QR123451234"


@pytest.fixture
def long_account(container):
    provider = container.portfolio_provider
    provider.positions = [replace(p, account_id=REAL_ACCOUNT) for p in provider.positions]
    return container


def test_rest_masks_account_numbers(long_account, demo_client):
    demo_client.portal.call(long_account.tick)
    response = demo_client.get("/api/portfolio")
    assert response.json()["positions"][0]["accounts"] == ["\u2022\u2022\u2022\u20221234"]
    assert REAL_ACCOUNT not in response.text


def test_ws_masks_account_numbers(long_account, demo_client):
    demo_client.portal.call(long_account.tick)
    with demo_client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
    assert first["data"]["positions"][0]["accounts"] == ["\u2022\u2022\u2022\u20221234"]


def test_service_keeps_the_full_number(long_account, demo_client):
    demo_client.portal.call(long_account.tick)
    assert long_account.portfolio.view().positions[0].accounts == [REAL_ACCOUNT]


# --- dropped sockets ---------------------------------------------------------------------


class FakeSocket:
    def __init__(self, hang=False, error=None, close_error=None):
        self.hang, self.error, self.close_error = hang, error, close_error
        self.sent, self.closed = [], []

    async def send_json(self, message):
        if self.hang:
            await asyncio.sleep(60)
        if self.error:
            raise self.error
        self.sent.append(message)

    async def close(self, code=1000):
        self.closed.append(code)
        if self.close_error == "hang":
            await asyncio.sleep(60)
        if self.close_error:
            raise self.close_error


@pytest.fixture
def quick_hub(monkeypatch):
    from mytrader.api import ws

    monkeypatch.setattr(ws, "SEND_TIMEOUT", 0.01)
    return Hub()


async def test_send_timeout_closes_the_socket(quick_hub):
    stuck, fine = FakeSocket(hang=True), FakeSocket()
    quick_hub.clients = {stuck, fine}
    await quick_hub.broadcast({"type": "status"})
    assert stuck.closed != []
    assert stuck not in quick_hub.clients
    assert fine.sent == [{"type": "status"}] and fine.closed == []


async def test_failed_send_closes_the_socket(quick_hub):
    broken = FakeSocket(error=RuntimeError("gone"))
    quick_hub.clients = {broken}
    await quick_hub.broadcast({"type": "status"})
    assert broken.closed != [] and quick_hub.clients == set()


@pytest.mark.parametrize("close_error", [RuntimeError("already closed"), "hang"])
async def test_a_bad_close_does_not_stop_the_broadcast(quick_hub, close_error):
    stuck, fine = FakeSocket(hang=True, close_error=close_error), FakeSocket()
    quick_hub.clients = {stuck, fine}
    await quick_hub.broadcast({"type": "status"})
    assert fine.sent == [{"type": "status"}]
    assert quick_hub.clients == {fine}


# --- equity history ------------------------------------------------------------------------


def _seed_baselines(container, rows):
    from mytrader.db import session_scope
    from mytrader.portfolio.tables import DailyBaseline

    with session_scope(container.engine) as s:
        for day, equity in rows:
            s.merge(DailyBaseline(day=day, equity=D(equity), positions_json="{}"))


def test_equity_history_ranges(demo_client, container):
    from datetime import date

    _seed_baselines(container, [
        (date(2026, 1, 5), "40000.50"), (date(2026, 8, 10), "45000"), (date(2026, 10, 20), "49000"),
        (date(2026, 11, 2), "50000"),
    ])
    one = demo_client.get("/api/equity-history?range=1m").json()
    assert [r["day"] for r in one if r["day"] < "2026-11-05"] == ["2026-10-20", "2026-11-02"]
    assert all(isinstance(r["equity"], str) for r in one)
    three = demo_client.get("/api/equity-history?range=3m").json()
    assert "2026-08-10" in [r["day"] for r in three] and "2026-01-05" not in [r["day"] for r in three]
    ytd = demo_client.get("/api/equity-history?range=ytd").json()
    assert ytd[0] == {"day": "2026-01-05", "equity": "40000.50"}
    assert [r["day"] for r in ytd] == sorted(r["day"] for r in ytd)


def test_equity_history_defaults_to_one_month(demo_client):
    assert demo_client.get("/api/equity-history").status_code == 200


@pytest.mark.parametrize("value", ["1d", "5y", "", "YTD2"])
def test_equity_history_rejects_bad_range(demo_client, value):
    assert demo_client.get("/api/equity-history", params={"range": value}).status_code == 422
