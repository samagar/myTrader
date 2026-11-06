"""Read-only Robinhood portfolio provider over the Trading MCP server.

The token this connects with is not read-only at the server. Read-only is enforced here and
nowhere else: every tool call goes through RobinhoodMcpProvider._call, which allows only
ALLOWED_TOOLS. Errors never carry response text, which can hold balances or account numbers.
"""
import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx2

from mytrader.models import AccountSnapshot, Position
from mytrader.providers.base import AuthExpired, ProviderError

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {"get_accounts", "get_portfolio", "get_equity_positions", "get_realized_pnl"}
)
MARKET_TIMEZONE = "America/New_York"


class ToolNotAllowed(Exception):
    """A tool outside the read-only allowlist was requested. Nothing was sent."""


def exception_leaves(exc: BaseException) -> Iterator[BaseException]:
    """The real exceptions inside any nesting of exception groups (anyio wraps them)."""
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            yield from exception_leaves(inner)
    else:
        yield exc


def _is_unauthorized(exc: BaseException) -> bool:
    return isinstance(exc, httpx2.HTTPStatusError) and exc.response.status_code == 401


def _decimal(value: Any, field: str) -> Decimal:
    """Exact Decimal from a string or int. A float has already lost precision, so it is refused."""
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        try:
            number = Decimal(value)
        except InvalidOperation:
            number = None
        if number is not None and number.is_finite():
            return number
    raise ProviderError(f"Robinhood field {field} is not a decimal string")


def _next_cursor(body: dict) -> str | None:
    """The next page's cursor. Live responses so far fit on one page, so its name is unconfirmed:
    any key mentioning a cursor or next page counts, so that a second page is not silently lost."""
    for holder in (body["data"], body):
        for key, value in holder.items():
            if value and ("cursor" in key or key.startswith("next")):
                if not isinstance(value, str):
                    raise ProviderError("Robinhood pagination field is not a string")
                return parse_qs(urlparse(value).query).get("cursor", [value])[0]
    return None


def _position(account: str, raw: dict) -> Position:
    qty = _decimal(raw["quantity"], "quantity")
    return Position(
        account_id=account,
        symbol=raw["symbol"],
        qty=-abs(qty) if raw["type"] == "short" else qty,
        avg_cost=_decimal(raw["average_buy_price"], "average_buy_price"),
        broker_price=None,  # the positions tool reports no price
    )


class RobinhoodMcpProvider:
    def __init__(self, session_factory: Callable[[], AbstractAsyncContextManager[Any]]) -> None:
        self._session_factory = session_factory
        self._session: Any = None
        self._tools: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    @asynccontextmanager
    async def _connected(self) -> AsyncIterator[None]:
        """One MCP session for everything inside, with failures mapped to provider errors."""
        async with self._lock:
            try:
                async with self._session_factory() as session:
                    await session.initialize()
                    self._tools = {t.name: t for t in (await session.list_tools()).tools}
                    self._session = session
                    try:
                        yield
                    finally:
                        self._session = None
                        self._tools = {}
            except Exception as exc:
                leaves = list(exception_leaves(exc))
                if any(isinstance(e, AuthExpired) or _is_unauthorized(e) for e in leaves):
                    raise AuthExpired("Robinhood sign-in is needed.") from None
                for e in leaves:
                    if isinstance(e, (ToolNotAllowed, ProviderError)):
                        raise e from None
                names = ", ".join(sorted({type(e).__name__ for e in leaves}))
                raise ProviderError(f"Robinhood request failed: {names}") from None

    async def _call(self, tool: str, args: dict) -> dict:
        """The only path to the server. Returns the response's structured content."""
        if tool not in ALLOWED_TOOLS:
            raise ToolNotAllowed(f"{tool} is not in the read-only allowlist")
        if self._session is None:
            async with self._connected():
                return await self._call(tool, args)
        offered = self._tools.get(tool)
        if offered is None:
            raise ToolNotAllowed(f"{tool} is not offered by the server")
        annotations = getattr(offered, "annotations", None)
        if annotations is not None and annotations.read_only_hint is False:
            raise ToolNotAllowed(f"{tool} is marked not read-only by the server")
        result = await self._session.call_tool(tool, args)
        if result.is_error:
            text = " ".join(getattr(c, "text", "") for c in result.content).lower()
            if "unauthorized" in text or "unauthenticated" in text:
                raise AuthExpired("Robinhood sign-in is needed.")
            raise ProviderError(f"Robinhood {tool} returned an error")
        body = result.structured_content
        if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
            raise ProviderError(f"Robinhood {tool} returned no structured data")
        return body

    async def _account_numbers(self) -> list[str]:
        body = await self._call("get_accounts", {})
        return [a["account_number"] for a in body["data"]["accounts"]]

    async def get_accounts(self) -> list[AccountSnapshot]:
        snapshots = []
        async with self._connected():
            for account in await self._account_numbers():
                data = (await self._call("get_portfolio", {"account_number": account}))["data"]
                snapshots.append(
                    AccountSnapshot(
                        account_id=account,
                        equity=_decimal(data["total_value"], "total_value"),
                        buying_power=_decimal(data["buying_power"]["buying_power"], "buying_power"),
                        as_of=datetime.now(timezone.utc),
                    )
                )
        return snapshots

    async def get_positions(self) -> list[Position]:
        positions: list[Position] = []
        async with self._connected():
            for account in await self._account_numbers():
                args = {"account_number": account}
                seen: set[str] = set()
                while True:
                    body = await self._call("get_equity_positions", args)
                    positions += [_position(account, p) for p in body["data"]["positions"]]
                    cursor = _next_cursor(body)
                    if cursor is None:
                        break
                    if cursor in seen:
                        raise ProviderError("Robinhood pagination repeated a page")
                    seen.add(cursor)
                    args = {"account_number": account, "cursor": cursor}
        return positions

    async def get_realized_pnl(self, day: date) -> Decimal:
        total = Decimal("0")
        async with self._connected():
            for account in await self._account_numbers():
                body = await self._call(
                    "get_realized_pnl",
                    {
                        "account_number": account,
                        "start_date": day.isoformat(),
                        "end_date": day.isoformat(),
                        "timezone": MARKET_TIMEZONE,
                    },
                )
                returns = body["data"]["total_returns"]
                if returns is not None:
                    total += _decimal(returns, "total_returns")
        return total
