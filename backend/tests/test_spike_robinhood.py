import json
import os
import stat
from contextlib import asynccontextmanager

import pytest
from mcp_types import CallToolResult, ListToolsResult, TextContent, Tool, ToolAnnotations

from spikes import robinhood_connect as rc


class FakeSession:
    def __init__(self, tools, payloads):
        self.tools, self.payloads, self.calls = tools, payloads, []

    async def initialize(self):
        return None

    async def list_tools(self):
        return ListToolsResult(tools=self.tools)

    async def call_tool(self, name, arguments=None):
        self.calls.append((name, arguments))
        return CallToolResult(content=[TextContent(text=json.dumps(self.payloads[name]))], is_error=False)


def tool(name, schema=None, read_only=None):
    ann = ToolAnnotations(read_only_hint=read_only) if read_only is not None else None
    return Tool(name=name, input_schema=schema or {"type": "object", "properties": {}}, annotations=ann)


@pytest.fixture
def out(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(rc, "ensure_ignored", lambda p: None)
    return tmp_path / "out"


async def test_run_end_to_end_with_fake_session(out):
    acct = {"type": "object", "properties": {"account_number": {"type": "string"}}, "required": ["account_number"]}
    session = FakeSession(
        [tool("get_accounts"), tool("get_portfolio", acct), tool("get_equity_positions", acct),
         tool("get_realized_pnl", {"type": "object", "properties": {"since": {}}, "required": ["since"]}),
         tool("something_else")],
        {"get_accounts": {"accounts": [{"account_number": "12345678"}, {"account_number": "87654321"}]},
         "get_portfolio": {"AAPL": 1}, "get_equity_positions": {"x": 1}},
    )

    @asynccontextmanager
    async def connect(storage):
        yield session

    assert await rc.run(connect=connect) == 0
    names = [c[0] for c in session.calls]
    assert names == ["get_accounts", "get_portfolio", "get_portfolio", "get_equity_positions", "get_equity_positions"]
    assert session.calls[1][1] == {"account_number": "12345678"}
    shapes = json.loads((out / "_shapes.json").read_text())
    assert shapes["tools"]["get_realized_pnl"]["skipped"].startswith("required parameter 'since'")
    blob = json.dumps(shapes)
    assert "12345678" not in blob and "AAPL" not in blob
    assert stat.S_IMODE(os.stat(out).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(out / "get_accounts.json").st_mode) == 0o600


async def test_allowlist_blocks_before_any_call():
    s = FakeSession([tool("other_tool")], {})
    client = rc.ReadOnlyClient(s, {"other_tool": s.tools[0]})
    with pytest.raises(PermissionError):
        await client.call("other_tool")
    assert s.calls == []


async def test_explicit_non_read_only_is_refused():
    t = tool("get_accounts", read_only=False)
    s = FakeSession([t], {"get_accounts": {}})
    with pytest.raises(PermissionError):
        await rc.ReadOnlyClient(s, {"get_accounts": t}).call("get_accounts")
    assert s.calls == []


def test_account_param_exact_match_only():
    sch = {"properties": {"account_number_filter": {}}, "required": ["account_number_filter"]}
    assert rc.plan_calls(sch, ["1"])[0] == []
    sch2 = {"properties": {"account_id": {}}, "required": ["account_id"]}
    assert rc.plan_calls(sch2, ["1", "2"])[0] == [{"account_id": "1"}, {"account_id": "2"}]
    assert rc.plan_calls(sch2, [])[0] == []


def test_refuses_to_write_when_not_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(rc, "REPO_ROOT", tmp_path)  # not a git repo => check-ignore fails
    monkeypatch.setattr(rc, "OUT_DIR", tmp_path / "o")
    with pytest.raises(PermissionError):
        rc.write_private("x.json", {"a": 1})
    assert not (tmp_path / "o").exists()


def test_real_output_dir_is_git_ignored():
    rc.ensure_ignored(rc.OUT_DIR / "get_accounts.json")


def test_scope_confirmation():
    url = "https://x/authorize?scope=read+trading.write+accounts"
    assert rc.requested_scopes(url) == ["read", "trading.write", "accounts"]
    assert rc.confirm_scopes(url, ask=lambda _: "yes") is True
    assert rc.confirm_scopes(url, ask=lambda _: "y") is False
    assert rc.confirm_scopes(url, ask=lambda _: "") is False
