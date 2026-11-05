"""Spike: connect to Robinhood's MCP server read-only and record response SHAPES.

Run from backend/:   .venv/bin/python -m spikes.robinhood_connect
You sign in on Robinhood's page in your own browser; this script never sees your password.
Tokens go to the macOS Keychain via `keyring`. Only the read-only tools in ALLOWED_TOOLS are
ever called, through ReadOnlyClient. Raw responses are written ONLY under the git-ignored
data/spike/robinhood/ (dir 0700, files 0600); never paste them into chat or commit them.
Only data/spike/robinhood/_shapes.json (value-free) is meant to be shared.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from spikes.shape import shape

SERVER_URL = "https://agent.robinhood.com/mcp/trading"
ALLOWED_TOOLS = ("get_accounts", "get_portfolio", "get_equity_positions", "get_realized_pnl")
ACCOUNT_PARAMS = ("account_number", "account_id")  # exact names only
RISKY_SCOPE_WORDS = ("trad", "order", "write", "transfer")  # "trad" matches trade/trading
KEYRING_SERVICE = "mytrader.robinhood.mcp"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "data" / "spike" / "robinhood"


# ---------- output safety ----------

def ensure_ignored(path: Path) -> None:
    """Refuse unless git says `path` is ignored (so raw data can never be committed)."""
    r = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=REPO_ROOT, capture_output=True)
    if r.returncode != 0:
        raise PermissionError("Output path is not git-ignored; refusing to write.")


def write_private(name: str, payload: Any) -> Path:
    path = OUT_DIR / name
    ensure_ignored(path)
    OUT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(OUT_DIR, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
    os.chmod(path, 0o600)
    return path


# ---------- read-only gate ----------

class ReadOnlyClient:
    """The ONLY place that calls session.call_tool."""

    def __init__(self, session: Any, tools: dict[str, Any]) -> None:
        self._session = session
        self._tools = tools

    async def call(self, name: str, arguments: dict | None = None) -> Any:
        if name not in ALLOWED_TOOLS:
            raise PermissionError(f"Tool {name!r} is not in the read-only allowlist.")
        tool = self._tools.get(name)
        if tool is None:
            raise PermissionError(f"Tool {name!r} is not offered by the server.")
        ann = getattr(tool, "annotations", None)
        if ann is not None and getattr(ann, "read_only_hint", None) is False:
            raise PermissionError(f"Tool {name!r} is marked not read-only by the server.")
        return await self._session.call_tool(name, arguments or {})


def extract_account_ids(payload: Any) -> dict[str, list[str]]:
    """Real account identifiers, kept separate per parameter name (exact key match)."""
    found: dict[str, list[str]] = {p: [] for p in ACCOUNT_PARAMS}

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ACCOUNT_PARAMS and isinstance(v, (str, int)) and not isinstance(v, bool):
                    if str(v) not in found[k]:
                        found[k].append(str(v))
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and o.strip()[:1] in ("{", "["):
            try:
                walk(json.loads(o))
            except ValueError:
                pass

    walk(payload)
    return found


def plan_calls(schema: dict, account_ids: dict[str, list[str]]) -> tuple[list[dict], str | None]:
    """Argument sets to call with, or ([], reason) when a required parameter can't be filled."""
    props = schema.get("properties") or {}
    required = list(schema.get("required") or [])
    acct_param = next((p for p in ACCOUNT_PARAMS if p in props), None)
    for p in required:
        if p != acct_param:
            return [], f"required parameter {p!r} cannot be filled"
    if acct_param is None:
        return [{}], None
    ids = account_ids.get(acct_param) or []
    if ids:
        return [{acct_param: a} for a in ids], None
    if acct_param in required:
        return [], f"required {acct_param!r} but get_accounts returned no such id"
    return [{}], None


# ---------- collection (testable core) ----------

async def collect_all(session: Any, storage: Any = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    await session.initialize()
    summary: dict[str, Any] = {"server": SERVER_URL, "tools": {}}
    summary["initialize_s"] = round(time.perf_counter() - t0, 3)
    listed = (await session.list_tools()).tools
    names = sorted(t.name for t in listed)
    print(f"Server offers {len(names)} tools:", ", ".join(names))
    summary["server_tool_names"] = names
    tools = {t.name: t for t in listed}
    client = ReadOnlyClient(session, tools)
    account_ids: dict[str, list[str]] = {p: [] for p in ACCOUNT_PARAMS}
    for tool in ALLOWED_TOOLS:
        if tool not in tools:
            print(f"  {tool}: not offered, skipped")
            summary["tools"][tool] = {"offered": False}
            continue
        schema = tools[tool].input_schema or {}
        arg_sets, reason = plan_calls(schema, account_ids)
        if reason:
            print(f"  {tool}: skipped ({reason})")
            summary["tools"][tool] = {"offered": True, "skipped": reason}
            continue
        results, timings, errored = [], [], False
        for a in arg_sets:
            t1 = time.perf_counter()
            res = await client.call(tool, a)
            timings.append(round(time.perf_counter() - t1, 3))
            errored = errored or bool(res.is_error)
            results.append(res.model_dump(mode="json", exclude_none=True))
        raw: Any = results[0] if len(results) == 1 else results
        if tool == "get_accounts":
            account_ids = extract_account_ids(raw)
        write_private(f"{tool}.json", raw)
        summary["tools"][tool] = {
            "offered": True,
            "input_properties": sorted((schema.get("properties") or {}).keys()),
            "calls": len(arg_sets),
            "seconds": timings,
            "is_error": errored,
            "shape": shape(raw),
        }
        print(f"  {tool}: {'ERROR' if errored else 'ok'} in {timings}s")
    print("Account ids seen:", {k: len(v) for k, v in account_ids.items()})
    return summary


async def run(args: argparse.Namespace | None = None, *, connect: Callable | None = None) -> int:
    storage = KeyringStorage()
    connect = connect or default_connect
    async with connect(storage) as session:
        summary = await collect_all(session, storage)
    summary["token_expires_in_s"] = storage.last_expires_in
    summary["refresh_token_issued"] = storage.has_refresh_token
    summary["granted_scopes"] = storage.granted_scopes
    summary["tokens_reused_from_keychain"] = storage.tokens_reused
    print("Token lifetime (expires_in s):", storage.last_expires_in, "| refresh token:", storage.has_refresh_token)
    print("Granted scopes:", storage.granted_scopes)
    p = write_private("_shapes.json", summary)
    print("Shapes and timings (no values) written to", p)
    return 0


# ---------- real connection (not exercised by tests) ----------

class KeyringStorage:
    """mcp TokenStorage backed by the OS keychain. Values are never printed."""

    def __init__(self) -> None:
        self.last_expires_in: int | None = None
        self.has_refresh_token: bool | None = None
        self.granted_scopes: list[str] | None = None
        self.tokens_reused = False
        self.redirect_uri: str | None = None

    def _get(self, key: str) -> str | None:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, key)

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        try:
            raw = self._get("tokens")
            tok = OAuthToken.model_validate_json(raw) if raw else None
            if tok is not None:
                self.tokens_reused = True
                self.granted_scopes = tok.scope.split() if tok.scope else []
                self.has_refresh_token = bool(tok.refresh_token)
            return tok
        except Exception as exc:  # message could echo token material: name only
            print(f"Stored tokens unreadable ({type(exc).__name__}); will sign in again.")
            return None

    async def set_tokens(self, tokens) -> None:
        import keyring
        self.last_expires_in = tokens.expires_in
        self.has_refresh_token = bool(tokens.refresh_token)
        self.granted_scopes = (tokens.scope or "").split() if tokens.scope else []
        keyring.set_password(KEYRING_SERVICE, "tokens", tokens.model_dump_json(exclude_none=True))

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        try:
            raw = self._get("client_info")
            info = OAuthClientInformationFull.model_validate_json(raw) if raw else None
            if info is not None and self.redirect_uri:
                if self.redirect_uri not in [str(u) for u in (info.redirect_uris or [])]:
                    return None  # registered for another callback port: register again
            return info
        except Exception as exc:
            print(f"Stored client info unreadable ({type(exc).__name__}); will re-register.")
            return None

    async def set_client_info(self, client_info) -> None:
        import keyring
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

    def log_message(self, *args: object) -> None:
        pass


def requested_scopes(auth_url: str) -> list[str]:
    q = parse_qs(urlparse(auth_url).query)
    return (q.get("scope") or [""])[0].split()


def confirm_scopes(auth_url: str, ask: Callable[[str], str] = input) -> bool:
    scopes = requested_scopes(auth_url)
    if scopes:
        print("Robinhood will be asked for these scopes:")
        for s in scopes:
            flag = "  <-- WARNING" if any(w in s.lower() for w in RISKY_SCOPE_WORDS) else ""
            print(f"  - {s}{flag}")
    else:
        print("The authorization request names no scopes (the server decides what is granted).")
    if any(w in s.lower() for s in scopes for w in RISKY_SCOPE_WORDS):
        print("At least one scope looks like it allows trading or writing. This app only reads.")
    try:
        return ask("Type 'yes' to open the browser and continue: ").strip().lower() == "yes"
    except EOFError:
        return False


async def redirect_handler(url: str) -> None:
    loop = asyncio.get_running_loop()
    ok = await loop.run_in_executor(None, confirm_scopes, url)
    if not ok:
        raise PermissionError("Scope confirmation declined; stopping before sign-in.")
    _Callback.params = {}
    _Callback.done.clear()
    print("Opening your browser for Robinhood sign-in...")
    if not webbrowser.open(url):
        print("Could not open a browser. Open this one-time sign-in link yourself:")
        print(url)


async def callback_handler():
    from mcp.shared.auth import AuthorizationCodeResult
    loop = asyncio.get_running_loop()
    if not await loop.run_in_executor(None, lambda: _Callback.done.wait(300)):
        raise TimeoutError("No sign-in callback within 5 minutes.")
    p = _Callback.params
    if "error" in p:
        raise RuntimeError("Authorization was refused.")
    return AuthorizationCodeResult(code=p["code"], state=p.get("state"), iss=p.get("iss"))


@contextlib.asynccontextmanager
async def default_connect(storage: KeyringStorage):
    import httpx2
    from mcp import ClientSession
    from mcp.client.auth import OAuthClientProvider
    from mcp.client.streamable_http import streamable_http_client
    from mcp.shared.auth import OAuthClientMetadata

    server = HTTPServer(("127.0.0.1", 0), _Callback)  # port 0: the OS picks a free port
    redirect_uri = f"http://127.0.0.1:{server.server_address[1]}/callback"
    storage.redirect_uri = redirect_uri
    metadata = OAuthClientMetadata(
        client_name="myTrader local dashboard",
        redirect_uris=[redirect_uri],
        grant_types=["authorization_code", "refresh_token"],
        response_types=["code"],
        token_endpoint_auth_method="none",
    )
    provider = OAuthClientProvider(
        server_url=SERVER_URL, client_metadata=metadata, storage=storage,
        redirect_handler=redirect_handler, callback_handler=callback_handler,
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        async with httpx2.AsyncClient(auth=provider, timeout=httpx2.Timeout(30, read=300)) as client:
            async with streamable_http_client(SERVER_URL, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    yield session
    finally:
        server.shutdown()


def main() -> int:
    logging.disable(logging.CRITICAL)  # library logs can carry URLs/token material
    sys.tracebacklimit = 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--forget", action="store_true", help="delete stored tokens from the Keychain and exit")
    args = ap.parse_args()
    if args.forget:
        import keyring
        for k in ("tokens", "client_info"):
            try:
                keyring.delete_password(KEYRING_SERVICE, k)
            except keyring.errors.PasswordDeleteError:
                pass
        print("Stored Robinhood credentials removed from Keychain.")
        return 0
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except BaseException as exc:  # name only: messages may carry token material
        inner = getattr(exc, "exceptions", None)
        names = ", ".join(type(e).__name__ for e in inner) if inner else ""
        print(f"Failed: {type(exc).__name__}{' (' + names + ')' if names else ''}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
