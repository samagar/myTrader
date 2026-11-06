"""Robinhood OAuth: Keychain storage, one interactive login, and silent background sessions.

Sign-in happens only in `python -m mytrader.robinhood_login`. Background sessions use the stored
token and refresh it; whenever that is not enough they raise AuthExpired and never open a browser.
Token values are never printed or logged, and exception text is not shown because it can carry them.
"""
import asyncio
import contextlib
import json
import logging
import threading
import time
import webbrowser
from collections.abc import AsyncIterator, Awaitable, Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2
import keyring
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
)

from mytrader.providers.base import AuthExpired

SERVER_URL = "https://agent.robinhood.com/mcp/trading"
KEYRING_SERVICE = "mytrader.robinhood.mcp"
DEFAULT_CALLBACK_PORT = 53682
RISKY_SCOPE_WORDS = ("trad", "order", "write", "transfer", "internal")  # "trad": trade, trading
SIGN_IN_NEEDED = "Robinhood sign-in is needed: run python -m mytrader.robinhood_login"

logging.getLogger("mcp.client.auth").setLevel(logging.CRITICAL + 1)  # its logs can carry token material


def redirect_uri(port: int) -> str:
    return f"http://127.0.0.1:{port}/callback"


class KeychainTokenStorage:
    """mcp TokenStorage on the OS keychain. In background mode a gap raises AuthExpired."""

    def __init__(self, redirect: str, *, background: bool) -> None:
        self._redirect = redirect
        self._background = background
        self.granted_scopes: list[str] | None = None

    async def get_tokens(self) -> OAuthToken | None:
        if not self._background:
            return None  # login always signs in afresh, so an old registration's token can't linger
        try:
            raw = keyring.get_password(KEYRING_SERVICE, "tokens")
            if raw:
                return OAuthToken.model_validate_json(raw)
        except Exception:  # its message could echo token material
            pass
        raise AuthExpired(SIGN_IN_NEEDED)

    async def set_tokens(self, tokens: OAuthToken) -> None:
        keyring.set_password(KEYRING_SERVICE, "tokens", tokens.model_dump_json(exclude_none=True))
        expires_at = "" if tokens.expires_in is None else str(time.time() + tokens.expires_in)
        keyring.set_password(KEYRING_SERVICE, "token_expires_at", expires_at)
        self.granted_scopes = tokens.scope.split() if tokens.scope else []

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        try:
            raw = keyring.get_password(KEYRING_SERVICE, "client_info")
            info = OAuthClientInformationFull.model_validate_json(raw) if raw else None
            if info is not None and self._redirect in [str(u) for u in info.redirect_uris or []]:
                return info
        except Exception:  # its message could echo client material
            pass
        if self._background:
            raise AuthExpired(SIGN_IN_NEEDED)
        return None  # login registers again, for the fixed callback port

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        keyring.set_password(KEYRING_SERVICE, "client_info", client_info.model_dump_json(exclude_none=True))

    def token_expiry(self) -> float | None:
        raw = keyring.get_password(KEYRING_SERVICE, "token_expires_at")
        return float(raw) if raw else None

    def load_discovery(self) -> dict | None:
        raw = keyring.get_password(KEYRING_SERVICE, "oauth_discovery")
        return json.loads(raw) if raw else None

    def save_discovery(self, discovery: dict) -> None:
        keyring.set_password(KEYRING_SERVICE, "oauth_discovery", json.dumps(discovery))


class _RestoringOAuth(OAuthClientProvider):
    """OAuthClientProvider that survives a process restart.

    The SDK keeps the token's expiry and the discovered token endpoint in memory only, so a new
    process would treat an expired token as valid, get a 401 and need a full sign-in instead of a
    refresh. These two overrides of its internals (mcp is pinned below 3) keep them in the Keychain.
    """

    async def _initialize(self) -> None:
        await super()._initialize()
        context, storage = self.context, self.context.storage
        context.token_expiry_time = storage.token_expiry()
        saved = storage.load_discovery()
        if saved:
            context.auth_server_url = saved["auth_server_url"]
            context.oauth_metadata = OAuthMetadata.model_validate(saved["oauth_metadata"])
            context.protected_resource_metadata = ProtectedResourceMetadata.model_validate(
                saved["protected_resource_metadata"]
            )

    async def _handle_token_response(self, response: httpx2.Response) -> None:
        await super()._handle_token_response(response)
        context = self.context
        if context.oauth_metadata and context.protected_resource_metadata:
            context.storage.save_discovery({
                "auth_server_url": context.auth_server_url,
                "oauth_metadata": context.oauth_metadata.model_dump(mode="json", exclude_none=True),
                "protected_resource_metadata": context.protected_resource_metadata.model_dump(
                    mode="json", exclude_none=True
                ),
            })


def build_auth(
    storage: KeychainTokenStorage,
    redirect_handler: Callable[[str], Awaitable[None]],
    callback_handler: Callable[[], Awaitable[AuthorizationCodeResult]],
    redirect: str,
    server_url: str = SERVER_URL,
) -> OAuthClientProvider:
    metadata = OAuthClientMetadata(
        client_name="myTrader local dashboard",
        redirect_uris=[redirect],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    return _RestoringOAuth(
        server_url=server_url, client_metadata=metadata, storage=storage,
        redirect_handler=redirect_handler, callback_handler=callback_handler,
    )


@contextlib.asynccontextmanager
async def _session(
    auth: OAuthClientProvider, server_url: str, timeout: httpx2.Timeout, transport: Any = None
) -> AsyncIterator[ClientSession]:
    async with httpx2.AsyncClient(auth=auth, timeout=timeout, transport=transport) as client:
        async with streamable_http_client(server_url, http_client=client) as (read, write):
            async with ClientSession(read, write) as session:
                yield session


# ---------- background: never signs in ----------

async def background_redirect(url: str) -> None:
    raise AuthExpired(SIGN_IN_NEEDED)


async def background_callback() -> AuthorizationCodeResult:
    raise AuthExpired(SIGN_IN_NEEDED)


@contextlib.asynccontextmanager
async def background_session(
    callback_port: int = DEFAULT_CALLBACK_PORT, *, server_url: str = SERVER_URL, transport: Any = None
) -> AsyncIterator[ClientSession]:
    """The session factory for RobinhoodMcpProvider. No browser, no callback server."""
    redirect = redirect_uri(callback_port)
    storage = KeychainTokenStorage(redirect, background=True)
    auth = build_auth(storage, background_redirect, background_callback, redirect, server_url)
    async with _session(auth, server_url, httpx2.Timeout(30), transport) as session:
        yield session


# ---------- interactive: only robinhood_login uses these ----------

class _Callback(BaseHTTPRequestHandler):
    params: dict[str, str] = {}
    done = threading.Event()

    def do_GET(self) -> None:  # noqa: N802
        q = parse_qs(urlparse(self.path).query)
        if "code" in q or "error" in q:
            type(self).params = {k: v[0] for k, v in q.items()}
            type(self).done.set()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"myTrader: sign-in finished. You can close this tab.")

    def log_message(self, *args: object) -> None:
        pass


def callback_server(port: int) -> HTTPServer:
    return HTTPServer(("127.0.0.1", port), _Callback)


def requested_scopes(auth_url: str) -> list[str]:
    return (parse_qs(urlparse(auth_url).query).get("scope") or [""])[0].split()


def confirm_sign_in(auth_url: str, ask: Callable[[str], str] = input) -> bool:
    scopes = requested_scopes(auth_url)
    if scopes:
        print("Robinhood will be asked for these scopes:")
        for s in scopes:
            flag = "  <-- WARNING" if any(w in s.lower() for w in RISKY_SCOPE_WORDS) else ""
            print(f"  - {s}{flag}")
    else:
        print("The authorization request names no scopes (the server decides what is granted).")
    print("This token is NOT read-only at Robinhood's server: it can reach order tools there.")
    print("Only myTrader's own allowlist keeps it read-only. The consent page will mention trading.")
    try:
        return ask("Type 'yes' to open the browser and continue: ").strip().lower() == "yes"
    except EOFError:
        return False


async def interactive_redirect(url: str) -> None:
    loop = asyncio.get_running_loop()
    if not await loop.run_in_executor(None, confirm_sign_in, url):
        raise PermissionError("Sign-in declined.")
    _Callback.params = {}
    _Callback.done.clear()
    print("Opening your browser for Robinhood sign-in...")
    if not webbrowser.open(url):
        print("Could not open a browser. Open this one-time sign-in link yourself:")
        print(url)


async def interactive_callback() -> AuthorizationCodeResult:
    loop = asyncio.get_running_loop()
    if not await loop.run_in_executor(None, lambda: _Callback.done.wait(300)):
        raise TimeoutError("No sign-in callback within 5 minutes.")
    p = _Callback.params
    if "error" in p:
        raise RuntimeError("Authorization was refused.")
    return AuthorizationCodeResult(code=p["code"], state=p.get("state"), iss=p.get("iss"))


@contextlib.asynccontextmanager
async def interactive_session(
    storage: KeychainTokenStorage, callback_port: int
) -> AsyncIterator[ClientSession]:
    redirect = redirect_uri(callback_port)
    server = callback_server(callback_port)
    auth = build_auth(storage, interactive_redirect, interactive_callback, redirect)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        async with _session(auth, SERVER_URL, httpx2.Timeout(30, read=300)) as session:
            yield session
    finally:
        server.shutdown()
        server.server_close()
