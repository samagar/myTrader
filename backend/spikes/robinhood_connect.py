"""Spike: connect to Robinhood's MCP server read-only, save redacted fixtures.

Run from backend/:   .venv/bin/python -m spikes.robinhood_connect
You sign in on Robinhood's page in your own browser. This script never sees your
password. Tokens go to the macOS Keychain via `keyring`, never to disk or stdout.
Only the four read-only tools in ALLOWED_TOOLS are ever called.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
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
    OAuthToken,
)

from spikes.redaction import is_clean, redact, shape

SERVER_URL = "https://agent.robinhood.com/mcp/trading"
ALLOWED_TOOLS = ("get_accounts", "get_portfolio", "get_equity_positions", "get_realized_pnl")
KEYRING_SERVICE = "mytrader.robinhood.mcp"
CALLBACK_PORT = 8765
REDIRECT_URI = f"http://localhost:{CALLBACK_PORT}/callback"
FIXTURE_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "robinhood"


class KeyringStorage:
    """mcp TokenStorage backed by the OS keychain. Values are never printed."""

    def __init__(self) -> None:
        self.last_expires_in: int | None = None
        self.has_refresh_token: bool | None = None

    async def get_tokens(self) -> OAuthToken | None:
        raw = keyring.get_password(KEYRING_SERVICE, "tokens")
        return OAuthToken.model_validate_json(raw) if raw else None

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.last_expires_in = tokens.expires_in
        self.has_refresh_token = bool(tokens.refresh_token)
        keyring.set_password(KEYRING_SERVICE, "tokens", tokens.model_dump_json(exclude_none=True))

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        raw = keyring.get_password(KEYRING_SERVICE, "client_info")
        return OAuthClientInformationFull.model_validate_json(raw) if raw else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        keyring.set_password(KEYRING_SERVICE, "client_info", client_info.model_dump_json(exclude_none=True))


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

    def log_message(self, *args: object) -> None:  # silence request logging (URLs carry codes)
        pass


async def redirect_handler(url: str) -> None:
    print("Opening your browser for Robinhood sign-in (approve access there)...")
    if not webbrowser.open(url):
        print("Could not open a browser. Open this URL yourself:\n", url)


async def callback_handler() -> AuthorizationCodeResult:
    loop = asyncio.get_running_loop()
    ok = await loop.run_in_executor(None, lambda: _Callback.done.wait(300))
    if not ok:
        raise TimeoutError("No sign-in callback within 5 minutes.")
    p = _Callback.params
    if "error" in p:
        raise RuntimeError(f"Authorization failed: {p.get('error')}")
    return AuthorizationCodeResult(code=p["code"], state=p.get("state"), iss=p.get("iss"))


def call_allowed_args(tool: str) -> None:
    if tool not in ALLOWED_TOOLS:
        raise PermissionError(f"Tool {tool!r} is not in the read-only allowlist.")


def mask(value: str) -> str:
    return "****" + value[-4:] if len(value) > 4 else "****"


def save_fixture(tool: str, raw: object, mapping: dict[str, str]) -> object:
    """The only place fixtures are written: redact, verify clean, then write."""
    red = redact(raw, mapping)
    if not is_clean(red):
        raise RuntimeError(f"Redaction check failed for {tool}; fixture NOT written.")
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    (FIXTURE_DIR / f"{tool}.json").write_text(json.dumps(red, indent=2, sort_keys=True) + "\n")
    return red


async def run(args: argparse.Namespace) -> int:
    storage = KeyringStorage()
    metadata = OAuthClientMetadata(
        client_name="myTrader local dashboard",
        redirect_uris=[REDIRECT_URI],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    provider = OAuthClientProvider(
        server_url=SERVER_URL,
        client_metadata=metadata,
        storage=storage,
        redirect_handler=redirect_handler,
        callback_handler=callback_handler,
    )
    server = HTTPServer(("127.0.0.1", CALLBACK_PORT), _Callback)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    mapping: dict[str, str] = {}
    summary: dict[str, object] = {"server": SERVER_URL, "tools": {}}
    try:
        client = httpx2.AsyncClient(auth=provider, timeout=httpx2.Timeout(30, read=300))
        async with client:
            async with streamable_http_client(SERVER_URL, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    t0 = time.perf_counter()
                    await session.initialize()
                    summary["initialize_s"] = round(time.perf_counter() - t0, 3)
                    listed = (await session.list_tools()).tools
                    names = sorted(t.name for t in listed)
                    print(f"Server offers {len(names)} tools:", ", ".join(names))
                    summary["server_tool_names"] = names
                    schemas = {t.name: (t.inputSchema or {}) for t in listed}
                    for tool in ALLOWED_TOOLS:
                        call_allowed_args(tool)
                        if tool not in schemas:
                            print(f"  {tool}: not offered by server, skipped")
                            summary["tools"][tool] = {"offered": False}
                            continue
                        props = (schemas[tool].get("properties") or {}).keys()
                        wants_account = [p for p in props if "account" in p.lower()]
                        arg_sets: list[dict] = [{}]
                        if wants_account and mapping:
                            arg_sets = [{wants_account[0]: real} for real in list(mapping)]
                        results, timings, errors = [], [], False
                        for a in arg_sets:
                            t1 = time.perf_counter()
                            res = await session.call_tool(tool, a)
                            timings.append(round(time.perf_counter() - t1, 3))
                            errors = errors or bool(res.isError)
                            results.append(res.model_dump(mode="json", exclude_none=True))
                        raw = results[0] if len(results) == 1 else results
                        red = save_fixture(tool, raw, mapping)
                        summary["tools"][tool] = {
                            "offered": True,
                            "input_properties": sorted(props),
                            "seconds": timings,
                            "is_error": errors,
                            "shape": shape(red),
                        }
                        print(f"  {tool}: {'ERROR' if errors else 'ok'} in {timings}s, fixture saved (redacted)")
                    print("Accounts seen:", ", ".join(mask(k) + " -> " + v for k, v in mapping.items()) or "none")
    finally:
        server.shutdown()
    summary["token_expires_in_s"] = storage.last_expires_in
    summary["refresh_token_issued"] = storage.has_refresh_token
    print("Token lifetime (expires_in seconds):", storage.last_expires_in, "| refresh token:", storage.has_refresh_token)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    (FIXTURE_DIR / "_run_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print("Run summary (shapes + timings, no values) written to", FIXTURE_DIR / "_run_summary.json")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forget", action="store_true", help="delete stored tokens from the Keychain and exit")
    args = ap.parse_args()
    if args.forget:
        for k in ("tokens", "client_info"):
            try:
                keyring.delete_password(KEYRING_SERVICE, k)
            except keyring.errors.PasswordDeleteError:
                pass
        print("Stored Robinhood credentials removed from Keychain.")
        return 0
    try:
        return asyncio.run(run(args))
    except Exception as exc:  # message only; never dump request objects that could carry tokens
        print(f"Failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
