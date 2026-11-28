import json
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx2
import pytest
from mcp_types import CallToolResult, ListToolsResult, TextContent, Tool, ToolAnnotations

from mytrader.models import Position
from mytrader.providers.base import AuthExpired, PortfolioProvider, ProviderError
from mytrader.providers.robinhood_mcp import ALLOWED_TOOLS, RobinhoodMcpProvider, ToolNotAllowed

FIXTURES = Path(__file__).parent / "fixtures" / "robinhood"
A, B = "TESTACCT01", "TESTACCT02"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def ok(body):
    return CallToolResult(content=[], structured_content=body["structured_content"], is_error=False)


class FakeSession:
    """Serves the synthetic fixtures the way the MCP server does."""

    def __init__(self, tools=None):
        self.calls = []
        self.opened = 0
        self.tools = tools or [
            Tool(name=n, input_schema={"type": "object"}, annotations=ToolAnnotations(read_only_hint=True))
            for n in sorted(ALLOWED_TOOLS)
        ]

    async def initialize(self):
        self.opened += 1

    async def list_tools(self):
        return ListToolsResult(tools=self.tools)

    async def call_tool(self, name, arguments=None):
        args = arguments or {}
        self.calls.append((name, args))
        body = fixture(name)
        if name == "get_accounts":
            return ok(body)
        key = args["account_number"]
        if args.get("cursor"):
            key = f"{key}|{args['cursor']}"
        return ok(body[key])


def factory_for(session):
    @asynccontextmanager
    async def factory():
        yield session

    return factory


@pytest.fixture
def session():
    return FakeSession()


@pytest.fixture
def provider_from_fixtures(session):
    return RobinhoodMcpProvider(factory_for(session))


def provider_with(call_tool, tools=None):
    s = FakeSession(tools)
    s.call_tool = call_tool
    return RobinhoodMcpProvider(factory_for(s))


def status_error(code):
    request = httpx2.Request("POST", "https://mcp.invalid/")
    return httpx2.HTTPStatusError("x", request=request, response=httpx2.Response(code, request=request))


@pytest.fixture
def provider_returning_401():
    async def call_tool(name, arguments=None):
        raise status_error(401)

    return provider_with(call_tool)


def by_key(positions):
    return {(p.account_id, p.symbol): p for p in positions}


def test_allowed_tools_are_exactly_the_five_reads():
    assert ALLOWED_TOOLS == frozenset(
        {"get_accounts", "get_portfolio", "get_equity_positions", "get_realized_pnl", "get_pnl_trade_history"}
    )


async def test_closed_trades_read_from_history_across_pages():
    def trade(sym, side, qty, price, gain, ts):
        return {"symbol": sym, "side": side, "quantity": qty, "price": price, "realized_gain": gain, "timestamp": ts}

    pages = {
        (A, None): {"trades": [trade("AAA", "sell", "10", "12.00", "20.00", "2026-11-17T15:00:00Z")], "next_cursor": "p2"},
        (A, "p2"): {"trades": [trade("BBB", "buy", "5", "9.00", "-5.00", "2026-11-18T15:00:00Z"), trade("OPT", "exercise", "1", "1", "1", "2026-11-18T16:00:00Z")]},
        (B, None): {"trades": []},
    }

    class S(FakeSession):
        async def call_tool(self, name, arguments=None):
            args = arguments or {}
            self.calls.append((name, args))
            if name == "get_accounts":
                return ok(fixture(name))
            assert name == "get_pnl_trade_history" and args["span"] == "3month"
            data = {"account_number": args["account_number"], "span": "3month", **pages[(args["account_number"], args.get("cursor"))]}
            return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    session = S()
    trades = await RobinhoodMcpProvider(factory_for(session)).get_closed_trades()
    assert [(t.symbol, t.side, t.qty, t.realized) for t in trades] == [
        ("BBB", "buy", Decimal("5"), Decimal("-5.00")), ("AAA", "sell", Decimal("10"), Decimal("20.00"))]


def test_implements_the_protocol(provider_from_fixtures):
    p: PortfolioProvider = provider_from_fixtures
    assert callable(p.get_accounts) and callable(p.get_positions) and callable(p.get_realized_pnl)


async def test_parses_positions_from_fixture(provider_from_fixtures):
    positions = await provider_from_fixtures.get_positions()
    assert positions and all(isinstance(p, Position) for p in positions)
    assert all(isinstance(p.qty, Decimal) for p in positions)
    assert all(isinstance(p.avg_cost, Decimal) for p in positions)


async def test_fractional_quantity_is_exact(provider_from_fixtures):
    p = by_key(await provider_from_fixtures.get_positions())[(A, "ZZQB")]
    assert p.qty == Decimal("0.1234") and p.avg_cost == Decimal("55.5000")
    assert p.broker_price is None  # the positions tool reports no price


async def test_short_type_gives_negative_qty(provider_from_fixtures):
    assert by_key(await provider_from_fixtures.get_positions())[(B, "ZZQS")].qty == Decimal("-7.0000")


async def test_negative_quantity_stays_negative():
    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            return ok(fixture(name))
        pos = {"average_buy_price": "1.00", "quantity": "-4.5", "symbol": "ZZQN", "type": "short"}
        return CallToolResult(content=[], structured_content={"data": {"positions": [pos]}}, is_error=False)

    positions = await provider_with(call_tool).get_positions()
    assert {p.qty for p in positions} == {Decimal("-4.5")}


async def test_follows_cursor_to_second_page(provider_from_fixtures, session):
    positions = await provider_from_fixtures.get_positions()
    assert (A, "ZZQC") in by_key(positions)
    calls = [a for n, a in session.calls if n == "get_equity_positions"]
    assert calls == [
        {"account_number": A},
        {"account_number": A, "cursor": "synthetic-page-2"},
        {"account_number": B},
    ]


@pytest.mark.parametrize(
    "extra, expected",
    [
        ({"next": "https://mcp.invalid/positions?cursor=abc&x=1"}, "abc"),
        ({"next_page_cursor": "abc"}, "abc"),
        ({"cursor": "abc"}, "abc"),
    ],
)
async def test_cursor_field_spelling_is_tolerated(extra, expected):
    seen = []

    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            data = {"accounts": [{"account_number": A}]}
        else:
            seen.append(arguments)
            data = {"positions": []}
            if "cursor" not in arguments:
                data.update(extra)
        return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    await provider_with(call_tool).get_positions()
    assert seen[1]["cursor"] == expected


async def test_repeating_cursor_fails_instead_of_looping():
    async def call_tool(name, arguments=None):
        data = {"accounts": [{"account_number": A}]} if name == "get_accounts" else {"positions": [], "next_cursor": "same"}
        return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    with pytest.raises(ProviderError):
        await provider_with(call_tool).get_positions()


async def test_same_symbol_in_two_accounts_stays_separate(provider_from_fixtures):
    positions = by_key(await provider_from_fixtures.get_positions())
    assert positions[(A, "ZZQA")].qty == Decimal("10.0000")
    assert positions[(B, "ZZQA")].qty == Decimal("2.5000")


async def test_accounts_aggregate_with_total_value_and_buying_power(provider_from_fixtures):
    accounts = {a.account_id: a for a in await provider_from_fixtures.get_accounts()}
    assert set(accounts) == {A, B}
    assert accounts[A].equity == Decimal("10100.10")
    assert accounts[A].buying_power == Decimal("2200.10")
    assert accounts[B].equity == Decimal("20200.20")
    assert accounts[A].as_of.tzinfo == timezone.utc
    assert accounts[A].as_of <= datetime.now(timezone.utc)


async def test_realized_pnl_sums_accounts_for_one_day(provider_from_fixtures, session):
    day = date(2001, 2, 3)
    assert await provider_from_fixtures.get_realized_pnl(day) == Decimal("10.30")
    calls = [a for n, a in session.calls if n == "get_realized_pnl"]
    assert calls == [
        {"account_number": x, "start_date": "2001-02-03", "end_date": "2001-02-03", "timezone": "America/New_York"}
        for x in (A, B)
    ]


def pnl_provider(total, points):
    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            data = {"accounts": [{"account_number": A}]}
        else:
            data = {"total_returns": total, "data_points": points}
        return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    return provider_with(call_tool)


def point(start="2001-02-03T00:00:00Z", end="2001-02-03T23:59:59Z", trades=0):
    return {"start_time": start, "end_time": end, "number_of_trades": trades, "realized_gain": None}


DAY = date(2001, 2, 3)


async def test_realized_pnl_null_total_with_no_trades_is_zero():
    assert await pnl_provider(None, [point(), point()]).get_realized_pnl(DAY) == Decimal("0")


@pytest.mark.parametrize("points", [[point(trades=1)], [point(), point(trades=2)], [point(trades=None)]])
async def test_realized_pnl_null_total_otherwise_raises(points):
    with pytest.raises(ProviderError):
        await pnl_provider(None, points).get_realized_pnl(DAY)


@pytest.mark.parametrize(
    "start, end",
    [
        ("2001-02-03T05:00:00Z", "2001-02-04T05:00:00Z"),  # the New York day, written in UTC
        ("2001-02-03T00:00:00-05:00", "2001-02-03T23:59:59-05:00"),
        ("2001-02-03T09:30:00", "2001-02-03T16:00:00"),  # no offset: read as New York
    ],
)
async def test_realized_pnl_accepts_windows_inside_the_day(start, end):
    assert await pnl_provider("1.50", [point(start, end)]).get_realized_pnl(DAY) == Decimal("1.50")


@pytest.mark.parametrize(
    "start, end",
    [
        ("2001-02-02T00:00:00Z", "2001-02-02T23:59:59Z"),  # the day before
        ("2001-02-04T00:00:00Z", "2001-02-04T23:59:59Z"),  # the day after
        ("2001-01-01T00:00:00Z", "2001-02-03T23:59:59Z"),  # a span ending on the day
        ("2001-02-03T00:00:00Z", "2001-02-05T00:00:00Z"),  # a span starting on the day
    ],
)
async def test_realized_pnl_raises_when_a_window_leaves_the_day(start, end):
    points = [point(), point(start, end)]
    with pytest.raises(ProviderError):
        await pnl_provider("1.50", points).get_realized_pnl(DAY)


@pytest.mark.parametrize("total", [None, "0", "0.00", 0])
async def test_realized_pnl_with_no_windows_and_no_total_is_zero(total):
    assert await pnl_provider(total, []).get_realized_pnl(DAY) == Decimal("0")


@pytest.mark.parametrize("total", ["1.50", "-0.01"])
async def test_realized_pnl_with_no_windows_and_a_total_cannot_be_trusted(total):
    with pytest.raises(ProviderError):
        await pnl_provider(total, []).get_realized_pnl(DAY)


async def test_one_empty_account_does_not_lose_the_others():
    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            return result({"accounts": [{"account_number": A}, {"account_number": B}]})
        empty = arguments["account_number"] == A
        data = {"total_returns": None if empty else "2.25", "data_points": [] if empty else [point()]}
        return result(data)

    def result(data):
        return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    assert await provider_with(call_tool).get_realized_pnl(DAY) == Decimal("2.25")


async def test_one_session_serves_a_whole_aggregate_call(provider_from_fixtures, session):
    await provider_from_fixtures.get_positions()
    assert session.opened == 1


@pytest.mark.parametrize("bad", [1.5, "NaN", "Infinity", "abc", True, None])
async def test_non_decimal_string_is_rejected(bad):
    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            return ok(fixture(name))
        pos = {"average_buy_price": "1.00", "quantity": bad, "symbol": "ZZQN", "type": "long"}
        return CallToolResult(content=[], structured_content={"data": {"positions": [pos]}}, is_error=False)

    with pytest.raises(ProviderError):
        await provider_with(call_tool).get_positions()


async def test_tool_outside_allowlist_is_refused(provider_from_fixtures, session):
    with pytest.raises(ToolNotAllowed):
        await provider_from_fixtures._call("place_equity_order", {})
    assert session.calls == [] and session.opened == 0


async def test_tool_marked_not_read_only_is_refused():
    s = FakeSession([Tool(name="get_accounts", input_schema={"type": "object"},
                          annotations=ToolAnnotations(read_only_hint=False))])
    with pytest.raises(ToolNotAllowed):
        await RobinhoodMcpProvider(factory_for(s)).get_accounts()
    assert s.calls == []


async def test_tool_the_server_does_not_offer_is_refused():
    s = FakeSession([Tool(name="get_portfolio", input_schema={"type": "object"})])
    with pytest.raises(ToolNotAllowed):
        await RobinhoodMcpProvider(factory_for(s)).get_accounts()
    assert s.calls == []


async def test_refusal_survives_task_group_wrapping():
    s = FakeSession([Tool(name="get_portfolio", input_schema={"type": "object"})])

    @asynccontextmanager
    async def factory():
        try:
            yield s
        except Exception as exc:
            raise ExceptionGroup("task group", [exc]) from None

    with pytest.raises(ToolNotAllowed):
        await RobinhoodMcpProvider(factory).get_accounts()


async def test_401_raises_auth_expired(provider_returning_401):
    with pytest.raises(AuthExpired):
        await provider_returning_401.get_accounts()


async def test_auth_failure_inside_exception_group_raises_auth_expired():
    @asynccontextmanager
    async def factory():
        raise ExceptionGroup("outer", [ExceptionGroup("inner", [AuthExpired("x")])])
        yield

    with pytest.raises(AuthExpired):
        await RobinhoodMcpProvider(factory).get_accounts()


async def test_401_tool_error_raises_auth_expired():
    async def call_tool(name, arguments=None):
        return CallToolResult(content=[TextContent(text="401 Unauthorized")], is_error=True)

    with pytest.raises(AuthExpired):
        await provider_with(call_tool).get_accounts()


async def test_tool_error_is_provider_error_without_its_text():
    async def call_tool(name, arguments=None):
        return CallToolResult(content=[TextContent(text="balance 12345 for acct")], is_error=True)

    with pytest.raises(ProviderError) as e:
        await provider_with(call_tool).get_accounts()
    assert not isinstance(e.value, AuthExpired)
    assert "12345" not in str(e.value)


async def test_transport_failure_reports_type_name_only():
    async def call_tool(name, arguments=None):
        raise RuntimeError("secret-looking detail 98765")

    with pytest.raises(ProviderError) as e:
        await provider_with(call_tool).get_accounts()
    assert "RuntimeError" in str(e.value) and "98765" not in str(e.value)


async def test_500_is_not_auth_expired():
    async def call_tool(name, arguments=None):
        raise status_error(500)

    with pytest.raises(ProviderError) as e:
        await provider_with(call_tool).get_accounts()
    assert not isinstance(e.value, AuthExpired)


async def test_missing_structured_content_is_provider_error():
    async def call_tool(name, arguments=None):
        return CallToolResult(content=[], is_error=False)

    with pytest.raises(ProviderError):
        await provider_with(call_tool).get_accounts()


def pages_provider(pages, **kwargs):
    """Serves one account whose position pages come from `pages`, in order."""
    remaining = iter(pages)

    async def call_tool(name, arguments=None):
        data = {"accounts": [{"account_number": A}]} if name == "get_accounts" else next(remaining)
        return CallToolResult(content=[], structured_content={"data": data}, is_error=False)

    s = FakeSession()
    s.call_tool = call_tool
    return RobinhoodMcpProvider(factory_for(s), **kwargs)


def row(symbol, kind="long", quantity="1.00"):
    return {"average_buy_price": "1.00", "quantity": quantity, "symbol": symbol, "type": kind}


@pytest.mark.parametrize(
    "extra",
    [
        {"has_more": True},
        {"pagination": {"next": "abc"}},
        {"page_token": "abc"},
        {"after": "abc"},
        {"has_more": False},
        {"total_count": 40},
    ],
)
async def test_unknown_data_key_fails_rather_than_truncating(extra):
    with pytest.raises(ProviderError):
        await pages_provider([{"positions": [row("ZZQA")], **extra}]).get_positions()


async def test_unknown_key_beside_data_fails_rather_than_truncating():
    async def call_tool(name, arguments=None):
        if name == "get_accounts":
            return ok(fixture(name))
        body = {"data": {"positions": []}, "guide": "x", "pagination": {"next": "abc"}}
        return CallToolResult(content=[], structured_content=body, is_error=False)

    with pytest.raises(ProviderError):
        await provider_with(call_tool).get_positions()


async def test_null_cursor_means_last_page():
    positions = await pages_provider([{"positions": [row("ZZQA")], "next_cursor": None}]).get_positions()
    assert [p.symbol for p in positions] == ["ZZQA"]


@pytest.mark.parametrize("value", [True, 7, {"a": 1}])
async def test_non_string_cursor_fails(value):
    with pytest.raises(ProviderError):
        await pages_provider([{"positions": [], "next_cursor": value}]).get_positions()


async def test_next_url_without_a_cursor_fails():
    with pytest.raises(ProviderError):
        await pages_provider([{"positions": [], "next": "https://mcp.invalid/p?page=2"}]).get_positions()


async def test_page_cap_fails_rather_than_truncating():
    pages = [{"positions": [row(f"ZZ{i}")], "next_cursor": f"c{i}"} for i in range(4)]
    with pytest.raises(ProviderError):
        await pages_provider(pages, max_pages=3).get_positions()


async def test_exactly_the_page_cap_is_allowed():
    pages = [{"positions": [row("ZZA")], "next_cursor": "c1"}, {"positions": [row("ZZB")]}]
    assert len(await pages_provider(pages, max_pages=2).get_positions()) == 2


def test_default_page_cap():
    assert RobinhoodMcpProvider(factory_for(FakeSession()))._max_pages == 100


async def test_symbol_repeated_across_pages_fails():
    pages = [{"positions": [row("ZZQA")], "next_cursor": "c1"}, {"positions": [row("ZZQA")]}]
    with pytest.raises(ProviderError):
        await pages_provider(pages).get_positions()


@pytest.mark.parametrize("kind", ["Long", "SHORT", "", "equity", None])
async def test_unknown_position_type_fails(kind):
    with pytest.raises(ProviderError) as e:
        await pages_provider([{"positions": [row("ZZQA", kind)]}]).get_positions()
    assert "ZZQA" not in str(e.value)


async def test_long_with_negative_quantity_stays_negative():
    positions = await pages_provider([{"positions": [row("ZZQA", "long", "-2.5")]}]).get_positions()
    assert positions[0].qty == Decimal("-2.5")


async def empty_accounts(name, arguments=None):
    return CallToolResult(content=[], structured_content={"data": {"accounts": []}}, is_error=False)


@pytest.mark.parametrize("method, args", [("get_accounts", ()), ("get_positions", ()), ("get_realized_pnl", (DAY,))])
async def test_empty_accounts_fails(method, args):
    with pytest.raises(ProviderError):
        await getattr(provider_with(empty_accounts), method)(*args)
