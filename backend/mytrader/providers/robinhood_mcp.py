"""Read-only Robinhood portfolio provider over the Trading MCP server.

The token this connects with is not read-only at the server. Read-only is enforced here and
nowhere else: every tool call goes through RobinhoodMcpProvider._call, which allows only
ALLOWED_TOOLS. Errors never carry response text, which can hold balances or account numbers.

Anything that could turn into a wrong number fails with ProviderError instead: an unfamiliar
pagination field, an unknown position type, a realized P&L total not provably for the asked day.
"""
import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx2

from mytrader.models import AccountSnapshot, ClosedTrade, Position
from mytrader.providers.base import AuthExpired, ProviderError

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {"get_accounts", "get_portfolio", "get_equity_positions", "get_realized_pnl", "get_pnl_trade_history"}
)
MARKET_TIMEZONE = "America/New_York"
MARKET_ZONE = ZoneInfo(MARKET_TIMEZONE)
DEFAULT_MAX_PAGES = 100
# No live response has shown a next page, so these spellings are guesses. Any other field fails.
CURSOR_KEYS = ("next_cursor", "next_page_cursor", "cursor", "next")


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
    """The next page's cursor, or None on the last page. An unfamiliar field might be announcing
    another page, so it fails here rather than letting a partial portfolio look complete."""
    data = body["data"]
    unknown = (set(data) - {"positions"}) | (set(body) - {"data", "guide"})
    if unknown - set(CURSOR_KEYS):
        raise ProviderError("Robinhood positions response has an unrecognized field")
    values = [h[k] for h in (data, body) for k in CURSOR_KEYS if h.get(k) not in (None, "")]
    if not values:
        return None
    if len(values) > 1 or not isinstance(values[0], str):
        raise ProviderError("Robinhood pagination field is not a single string")
    if "://" not in values[0]:
        return values[0]
    cursors = parse_qs(urlparse(values[0]).query).get("cursor")
    if not cursors:
        raise ProviderError("Robinhood pagination link has no cursor")
    return cursors[0]


def _position(account: str, raw: dict) -> Position:
    qty = _decimal(raw["quantity"], "quantity")
    kind = raw["type"]
    if kind not in ("long", "short"):
        raise ProviderError("Robinhood position has an unknown type")
    return Position(
        account_id=account,
        symbol=raw["symbol"],
        qty=-abs(qty) if kind == "short" else qty,
        avg_cost=_decimal(raw["average_buy_price"], "average_buy_price"),
        broker_price=None,  # the positions tool reports no price
    )


def _timestamp(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=MARKET_ZONE)


def _within_day(start: datetime, end: datetime, day: date) -> bool:
    """Whether start..end sits inside `day`, read in market time or in the offset it is written
    in, since the server may or may not honour the timezone argument."""
    for zone in (MARKET_ZONE, start.tzinfo):
        opens = datetime.combine(day, time.min, zone)
        closes = datetime.combine(day + timedelta(days=1), time.min, zone)
        if opens <= start <= end <= closes:
            return True
    return False


def _realized_for_day(data: dict, day: date) -> Decimal:
    """One account's realized P&L. An ignored date argument would return a multi-day total, so
    the total counts only if the returned windows prove it covers just this day. No windows and
    no total is an account with nothing realized that day."""
    points = data["data_points"]
    total = data["total_returns"]
    if not points:
        if total is None or _decimal(total, "total_returns") == 0:
            return Decimal("0")
        raise ProviderError("Robinhood realized P&L has a total but no windows to check")
    for point in points:
        if not _within_day(_timestamp(point["start_time"]), _timestamp(point["end_time"]), day):
            raise ProviderError("Robinhood realized P&L is not for the requested day")
    if total is not None:
        return _decimal(total, "total_returns")
    if any(point["number_of_trades"] != 0 for point in points):
        raise ProviderError("Robinhood realized P&L has trades but no total")
    return Decimal("0")


class RobinhoodMcpProvider:
    def __init__(
        self,
        session_factory: Callable[[], AbstractAsyncContextManager[Any]],
        *,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> None:
        self._session_factory = session_factory
        self._max_pages = max_pages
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
        accounts = [a["account_number"] for a in body["data"]["accounts"]]
        if not accounts:
            raise ProviderError("Robinhood returned no accounts")
        return accounts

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

    async def _account_positions(self, account: str) -> list[Position]:
        positions: list[Position] = []
        symbols: set[str] = set()
        cursors: set[str] = set()
        args = {"account_number": account}
        for _ in range(self._max_pages):
            body = await self._call("get_equity_positions", args)
            page = [_position(account, p) for p in body["data"]["positions"]]
            page_symbols = {p.symbol for p in page}
            if page_symbols & symbols:
                raise ProviderError("Robinhood pagination repeated a position")
            symbols |= page_symbols
            positions += page
            cursor = _next_cursor(body)
            if cursor is None:
                return positions
            if cursor in cursors:
                raise ProviderError("Robinhood pagination repeated a page")
            cursors.add(cursor)
            args = {"account_number": account, "cursor": cursor}
        raise ProviderError("Robinhood positions exceeded the page limit")

    async def get_positions(self) -> list[Position]:
        positions: list[Position] = []
        async with self._connected():
            for account in await self._account_numbers():
                positions += await self._account_positions(account)
        return positions

    async def get_realized_by_account(self, day: date) -> dict[str, Decimal]:
        out: dict[str, Decimal] = {}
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
                out[account] = _realized_for_day(body["data"], day)
        return out

    async def get_closed_trades(self, span: str = "3month") -> list[ClosedTrade]:
        """Closing trades with their realized gain, newest first. `span` is week, month, 3month, ytd or all."""
        out: list[ClosedTrade] = []
        async with self._connected():
            for account in await self._account_numbers():
                args = {"account_number": account, "span": span}
                cursors: set[str] = set()
                for _ in range(self._max_pages):
                    data = (await self._call("get_pnl_trade_history", args))["data"]
                    for t in data["trades"]:
                        side = str(t["side"]).lower()
                        if side not in ("buy", "sell"):
                            continue  # not a plain stock trade
                        out.append(ClosedTrade(
                            account_id=account, symbol=t["symbol"], side=side,
                            qty=abs(_decimal(t["quantity"], "quantity")), price=_decimal(t["price"], "price"),
                            realized=_decimal(t["realized_gain"], "realized_gain"), ts=_timestamp(t["timestamp"]),
                        ))
                    cursor = data.get("next_cursor")
                    if not cursor:
                        break
                    if not isinstance(cursor, str) or cursor in cursors:
                        raise ProviderError("Robinhood trade history pagination repeated a page")
                    cursors.add(cursor)
                    args = {"account_number": account, "span": span, "cursor": cursor}
                else:
                    raise ProviderError("Robinhood trade history exceeded the page limit")
        return sorted(out, key=lambda t: t.ts, reverse=True)

    async def get_realized_pnl(self, day: date) -> Decimal:
        by_account = await self.get_realized_by_account(day)
        self.last_realized_by_account = by_account  # read by the account book after a sync
        return sum(by_account.values(), Decimal("0"))
