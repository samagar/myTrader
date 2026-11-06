import asyncio
import json
import logging
import threading
import time
from functools import partial
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from keyring.errors import PasswordDeleteError
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthToken

from mytrader import robinhood_login
from mytrader.config import load_settings
from mytrader.providers import robinhood_auth as ra
from mytrader.providers.base import AuthExpired
from mytrader.providers.robinhood_mcp import RobinhoodMcpProvider

MCP_URL = "https://mcp.invalid/mcp/trading"
AUTH = "https://auth.invalid"
TOKEN_URL = f"{AUTH}/oauth/token"
REDIRECT = "http://127.0.0.1:53682/callback"


class FakeKeyring:
    """Stands in for the macOS Keychain: no test touches the real one."""

    def __init__(self):
        self.items = {}

    def get_password(self, service, key):
        assert service == "mytrader.robinhood.mcp"
        return self.items.get(key)

    def set_password(self, service, key, value):
        assert service == "mytrader.robinhood.mcp"
        self.items[key] = value

    def delete_password(self, service, key):
        assert service == "mytrader.robinhood.mcp"
        if key not in self.items:
            raise PasswordDeleteError("missing")
        del self.items[key]


@pytest.fixture(autouse=True)
def keychain(monkeypatch):
    fake = FakeKeyring()
    monkeypatch.setattr(ra, "keyring", fake)
    return fake


@pytest.fixture(autouse=True)
def browser(monkeypatch):
    opened = []

    def fake_open(url):
        opened.append(url)
        return True

    monkeypatch.setattr(ra.webbrowser, "open", fake_open)
    return opened


def store_client(keychain, redirect=REDIRECT, issuer=None):
    keychain.items["client_info"] = OAuthClientInformationFull(
        client_id="client-1", redirect_uris=[redirect], token_endpoint_auth_method="none", issuer=issuer
    ).model_dump_json()


def store_tokens(keychain, expires_at=None):
    keychain.items["tokens"] = OAuthToken(
        access_token="old-access", refresh_token="old-refresh", expires_in=100, scope="internal"
    ).model_dump_json()
    if expires_at is not None:
        keychain.items["token_expires_at"] = str(expires_at)


class MockServer:
    """A local stand-in for the MCP resource and its authorization server."""

    def __init__(self, valid_token="new-access", refresh_status=200):
        self.valid_token = valid_token
        self.refresh_status = refresh_status
        self.token_posts = []
        self.resource_auth = []
        self.registrations = 0

    def __call__(self, request):
        url = str(request.url)
        if url.startswith(MCP_URL):
            bearer = request.headers.get("authorization", "")
            self.resource_auth.append(bearer)
            if bearer == f"Bearer {self.valid_token}":
                return httpx2.Response(200, json={"ok": True})
            return httpx2.Response(401)
        if "oauth-protected-resource" in url:
            return httpx2.Response(200, json={"resource": MCP_URL, "authorization_servers": [AUTH]})
        if "oauth-authorization-server" in url:
            return httpx2.Response(200, json={
                "issuer": AUTH, "authorization_endpoint": f"{AUTH}/authorize", "token_endpoint": TOKEN_URL,
                "registration_endpoint": f"{AUTH}/register", "response_types_supported": ["code"],
                "code_challenge_methods_supported": ["S256"],
            })
        if url == f"{AUTH}/register":
            self.registrations += 1
            return httpx2.Response(201, json={"client_id": "client-new", "redirect_uris": [REDIRECT],
                                              "token_endpoint_auth_method": "none"})
        if url == TOKEN_URL:
            form = parse_qs(request.content.decode())
            self.token_posts.append(form)
            if form["grant_type"] == ["refresh_token"] and self.refresh_status != 200:
                return httpx2.Response(self.refresh_status, json={"error": "invalid_grant"})
            return httpx2.Response(200, json={"access_token": self.valid_token, "token_type": "Bearer",
                                              "expires_in": 477648, "refresh_token": "new-refresh",
                                              "scope": "internal"})
        return httpx2.Response(404)


async def fetch_with(auth, server):
    async with httpx2.AsyncClient(auth=auth, transport=httpx2.MockTransport(server)) as client:
        return await client.post(MCP_URL, json={})


def background_auth():
    storage = ra.KeychainTokenStorage(REDIRECT, background=True)
    return ra.build_auth(storage, ra.background_redirect, ra.background_callback, REDIRECT, MCP_URL), storage


def save_discovery(keychain):
    keychain.items["oauth_discovery"] = json.dumps({
        "auth_server_url": AUTH,
        "oauth_metadata": {"issuer": AUTH, "authorization_endpoint": f"{AUTH}/authorize",
                           "token_endpoint": TOKEN_URL, "response_types_supported": ["code"]},
        "protected_resource_metadata": {"resource": MCP_URL, "authorization_servers": [AUTH]},
    })


# ---------- background mode never signs in ----------

async def test_background_redirect_raises_and_opens_no_browser(browser):
    with pytest.raises(AuthExpired):
        await ra.background_redirect("https://auth.invalid/authorize?scope=internal")
    assert browser == []


async def test_background_callback_raises():
    with pytest.raises(AuthExpired):
        await ra.background_callback()


async def test_background_missing_tokens_raises():
    with pytest.raises(AuthExpired):
        await ra.KeychainTokenStorage(REDIRECT, background=True).get_tokens()


async def test_background_unreadable_tokens_raise(keychain):
    keychain.items["tokens"] = "not json"
    with pytest.raises(AuthExpired):
        await ra.KeychainTokenStorage(REDIRECT, background=True).get_tokens()


async def test_background_missing_client_raises():
    with pytest.raises(AuthExpired):
        await ra.KeychainTokenStorage(REDIRECT, background=True).get_client_info()


async def test_background_client_for_other_redirect_raises(keychain):
    store_client(keychain, "http://127.0.0.1:1111/callback")
    with pytest.raises(AuthExpired):
        await ra.KeychainTokenStorage(REDIRECT, background=True).get_client_info()


async def test_expired_token_is_refreshed_without_sign_in(keychain, browser):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() - 10)
    save_discovery(keychain)
    server = MockServer()
    auth, _ = background_auth()
    response = await fetch_with(auth, server)
    assert response.status_code == 200 and browser == []
    assert [f["grant_type"] for f in server.token_posts] == [["refresh_token"]]
    assert server.token_posts[0]["refresh_token"] == ["old-refresh"]
    assert server.resource_auth == ["Bearer new-access"]
    stored = OAuthToken.model_validate_json(keychain.items["tokens"])
    assert stored.access_token == "new-access" and stored.refresh_token == "new-refresh"
    assert float(keychain.items["token_expires_at"]) > time.time() + 400000


async def test_unexpired_token_is_used_as_is(keychain):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() + 1000)
    server = MockServer(valid_token="old-access")
    auth, _ = background_auth()
    assert (await fetch_with(auth, server)).status_code == 200
    assert server.token_posts == []


async def test_failed_refresh_raises_auth_expired_without_browser(keychain, browser):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() - 10)
    save_discovery(keychain)
    auth, _ = background_auth()
    with pytest.raises(AuthExpired):
        await fetch_with(auth, MockServer(refresh_status=400))
    assert browser == []


async def test_server_rejecting_token_raises_auth_expired_without_browser(keychain, browser):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() + 1000)
    auth, _ = background_auth()
    with pytest.raises(AuthExpired):
        await fetch_with(auth, MockServer())
    assert browser == []


async def test_provider_sees_auth_expired_through_the_real_transport(keychain, browser):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() + 1000)
    factory = partial(ra.background_session, server_url=MCP_URL, transport=httpx2.MockTransport(MockServer()))
    with pytest.raises(AuthExpired):
        await asyncio.wait_for(RobinhoodMcpProvider(factory).get_accounts(), 10)
    assert browser == []


async def test_provider_sees_auth_expired_when_nothing_is_stored(browser):
    factory = partial(ra.background_session, server_url=MCP_URL, transport=httpx2.MockTransport(MockServer()))
    with pytest.raises(AuthExpired):
        await asyncio.wait_for(RobinhoodMcpProvider(factory).get_accounts(), 10)
    assert browser == []


async def test_background_set_client_info_raises_before_writing(keychain):
    store_client(keychain)
    before = dict(keychain.items)
    new = OAuthClientInformationFull(client_id="other", redirect_uris=[REDIRECT])
    with pytest.raises(AuthExpired):
        await ra.KeychainTokenStorage(REDIRECT, background=True).set_client_info(new)
    assert keychain.items == before


async def test_background_never_posts_a_registration(keychain, browser):
    # The stored registration names another issuer, so the SDK drops it and would register again.
    store_client(keychain, issuer="https://other.invalid")
    store_tokens(keychain, expires_at=time.time() + 1000)
    before = dict(keychain.items)
    server = MockServer()
    auth, _ = background_auth()
    with pytest.raises(AuthExpired):
        await fetch_with(auth, server)
    assert server.registrations == 0 and browser == []
    assert keychain.items == before


# ---------- unreadable stored expiry or discovery ----------

BAD_STORED = [
    ("token_expires_at", "not a number"),
    ("token_expires_at", "nan"),
    ("token_expires_at", "inf"),
    ("oauth_discovery", "not json"),
    ("oauth_discovery", "[]"),
    ("oauth_discovery", '{"auth_server_url": "x", "oauth_metadata": {"issuer": "bad"}}'),
]


@pytest.mark.parametrize("key, value", BAD_STORED)
async def test_background_unreadable_stored_value_raises(keychain, browser, key, value):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() + 1000)
    keychain.items[key] = value
    auth, _ = background_auth()
    with pytest.raises(AuthExpired):
        await fetch_with(auth, MockServer(valid_token="old-access"))
    assert browser == []


async def signed_in_through(server):
    seen = {}

    async def redirect(url):
        seen["state"] = parse_qs(urlparse(url).query)["state"][0]

    async def callback():
        return AuthorizationCodeResult(code="code-1", state=seen["state"])

    storage = ra.KeychainTokenStorage(REDIRECT, background=False)
    return await fetch_with(ra.build_auth(storage, redirect, callback, REDIRECT, MCP_URL), server)


@pytest.mark.parametrize("key, value", BAD_STORED)
async def test_login_ignores_unreadable_stored_value_and_repairs_it(keychain, key, value):
    keychain.items[key] = value
    assert (await signed_in_through(MockServer())).status_code == 200
    storage = ra.KeychainTokenStorage(REDIRECT, background=True)
    assert storage.token_expiry() > time.time()
    assert str(storage.load_discovery().oauth_metadata.token_endpoint) == TOKEN_URL


def test_empty_discovery_round_trips_so_login_can_always_overwrite():
    ra.KeychainTokenStorage(REDIRECT, background=False).save_discovery(ra.Discovery(None, None, None))
    assert ra.KeychainTokenStorage(REDIRECT, background=True).load_discovery() == ra.Discovery(None, None, None)


def test_forget_clears_every_stored_key(keychain):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() + 1000)
    save_discovery(keychain)
    keychain.items["token_expires_at"] = "not a number"
    ra.forget()
    assert keychain.items == {}
    ra.forget()  # nothing left: still fine


def test_login_forget_flag_removes_keys_without_signing_in(keychain, monkeypatch, capsys):
    async def never(port):
        raise AssertionError("must not sign in")

    monkeypatch.setattr(robinhood_login, "sign_in", never)
    store_client(keychain)
    assert robinhood_login.main(["--forget"]) == 0
    assert keychain.items == {}


# ---------- interactive login ----------

def test_login_always_starts_from_a_fresh_sign_in(keychain):
    store_tokens(keychain, expires_at=time.time() + 1000)
    storage = ra.KeychainTokenStorage(REDIRECT, background=False)
    assert asyncio.run(storage.get_tokens()) is None


async def test_login_reuses_matching_registration_and_drops_other(keychain):
    storage = ra.KeychainTokenStorage(REDIRECT, background=False)
    store_client(keychain)
    assert (await storage.get_client_info()).client_id == "client-1"
    store_client(keychain, "http://127.0.0.1:1111/callback")
    assert await storage.get_client_info() is None


async def test_login_then_background_refresh_end_to_end(keychain, browser):
    store_client(keychain, "http://127.0.0.1:1111/callback")  # the spike's random-port registration
    server = MockServer()
    seen = {}

    async def redirect(url):
        seen["state"] = parse_qs(urlparse(url).query)["state"][0]

    async def callback():
        return AuthorizationCodeResult(code="code-1", state=seen["state"])

    storage = ra.KeychainTokenStorage(REDIRECT, background=False)
    auth = ra.build_auth(storage, redirect, callback, REDIRECT, MCP_URL)
    assert (await fetch_with(auth, server)).status_code == 200
    assert OAuthClientInformationFull.model_validate_json(keychain.items["client_info"]).client_id == "client-new"
    assert storage.granted_scopes == ["internal"]

    # The token later expires. A fresh process must refresh at the discovered endpoint.
    keychain.items["token_expires_at"] = str(time.time() - 10)
    server.valid_token = "newer-access"
    server.token_posts.clear()
    auth, _ = background_auth()
    assert (await fetch_with(auth, server)).status_code == 200
    assert server.token_posts[0]["grant_type"] == ["refresh_token"]
    assert server.token_posts[0]["client_id"] == ["client-new"]


def test_confirm_shows_scopes_flags_risk_and_states_the_limit(capsys):
    url = "https://x/authorize?scope=internal+read+accounts"
    assert ra.confirm_sign_in(url, ask=lambda _: "yes") is True
    out = capsys.readouterr().out
    assert "internal  <-- WARNING" in out and "accounts" in out
    assert "read  <-- WARNING" not in out
    assert "order tools" in out and "NOT read-only" in out


def test_limit_is_stated_even_with_no_scopes_listed(capsys):
    ra.confirm_sign_in("https://x/authorize", ask=lambda _: "no")
    assert "order tools" in capsys.readouterr().out


@pytest.mark.parametrize("scope", ["trading", "mcp:trading", "orders", "transfer", "write", "internal"])
def test_risky_scopes_are_flagged(scope, capsys):
    ra.confirm_sign_in(f"https://x/authorize?scope={scope}", ask=lambda _: "no")
    assert "WARNING" in capsys.readouterr().out


@pytest.mark.parametrize("answer", ["y", "", "no", "yes please"])
def test_anything_but_yes_declines(answer):
    assert ra.confirm_sign_in("https://x/a", ask=lambda _: answer) is False


def test_eof_declines():
    def ask(_):
        raise EOFError

    assert ra.confirm_sign_in("https://x/a", ask=ask) is False


async def test_declined_login_opens_no_browser(monkeypatch, browser):
    monkeypatch.setattr(ra, "confirm_sign_in", lambda url: False)
    with pytest.raises(PermissionError):
        await ra.interactive_redirect("https://x/a")
    assert browser == []


async def test_accepted_login_opens_browser_and_resets_callback(monkeypatch, browser):
    ra._Callback.params = {"code": "old"}
    ra._Callback.done.set()
    monkeypatch.setattr(ra, "confirm_sign_in", lambda url: True)
    await ra.interactive_redirect("https://x/a")
    assert browser == ["https://x/a"]
    assert ra._Callback.params == {} and not ra._Callback.done.is_set()


def test_redirect_uri_is_loopback_on_the_given_port():
    assert ra.redirect_uri(53682) == REDIRECT


def test_callback_server_binds_loopback_only():
    server = ra.callback_server(0)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_auth_logging_is_silenced():
    assert logging.getLogger("mcp.client.auth.oauth2").getEffectiveLevel() > logging.CRITICAL


def test_callback_port_default_and_override(tmp_path):
    assert load_settings(None).robinhood.callback_port == 53682
    cfg = tmp_path / "c.yaml"
    cfg.write_text("robinhood:\n  callback_port: 50000\n")
    assert load_settings(cfg).robinhood.callback_port == 50000


def test_login_failure_prints_type_names_only(monkeypatch, capsys):
    async def boom(port):
        raise ExceptionGroup("g", [ValueError("token-abc-secret")])

    monkeypatch.setattr(robinhood_login, "sign_in", boom)
    assert robinhood_login.main() == 1
    captured = capsys.readouterr()
    assert "ValueError" in captured.err
    assert "token-abc-secret" not in captured.out + captured.err


def test_login_success_names_scopes_not_tokens(monkeypatch, capsys):
    async def fine(port):
        assert port == 53682
        return ["internal"]

    monkeypatch.setattr(robinhood_login, "sign_in", fine)
    assert robinhood_login.main() == 0
    assert "internal" in capsys.readouterr().out


# --- the Keychain can stop to ask for permission, so it stays off the event loop --------


class ThreadRecordingKeyring(FakeKeyring):
    def __init__(self, items):
        self.items = items
        self.threads = []

    def get_password(self, service, key):
        self.threads.append(("get", key, threading.get_ident()))
        return super().get_password(service, key)

    def set_password(self, service, key, value):
        self.threads.append(("set", key, threading.get_ident()))
        super().set_password(service, key, value)


@pytest.fixture
def recording(keychain, monkeypatch):
    fake = ThreadRecordingKeyring(keychain.items)
    monkeypatch.setattr(ra, "keyring", fake)
    return fake


def on_loop(recording):
    loop_thread = threading.get_ident()
    return [(op, key) for op, key, thread in recording.threads if thread == loop_thread]


async def test_token_refresh_never_touches_the_keychain_on_the_loop(keychain, recording):
    store_client(keychain)
    store_tokens(keychain, expires_at=time.time() - 10)
    save_discovery(keychain)
    auth, _ = background_auth()
    assert (await fetch_with(auth, MockServer())).status_code == 200
    seen = {(op, key) for op, key, _ in recording.threads}
    assert {("get", "tokens"), ("get", "client_info"), ("get", "token_expires_at"),
            ("get", "oauth_discovery"), ("set", "tokens")} <= seen
    assert on_loop(recording) == []


async def test_sign_in_never_touches_the_keychain_on_the_loop(recording):
    assert (await signed_in_through(MockServer())).status_code == 200
    seen = {(op, key) for op, key, _ in recording.threads}
    assert {("set", "client_info"), ("set", "tokens"), ("set", "oauth_discovery")} <= seen
    assert on_loop(recording) == []


async def test_a_slow_keychain_does_not_block_the_loop(keychain, monkeypatch):
    release = threading.Event()

    class Prompting(FakeKeyring):
        def get_password(self, service, key):
            release.wait(5)
            return None

    monkeypatch.setattr(ra, "keyring", Prompting())
    read = asyncio.create_task(ra.KeychainTokenStorage(REDIRECT, background=True).get_tokens())
    await asyncio.sleep(0.01)  # returns only if the loop is free
    assert not read.done()
    release.set()
    with pytest.raises(AuthExpired):
        await read
