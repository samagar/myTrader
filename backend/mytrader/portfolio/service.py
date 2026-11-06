"""Portfolio view and day P&L.

Day P&L is realized P&L plus the day move of open positions, never a change in equity, so
deposits and withdrawals do not count. Equity comes from the broker and is never summed from
positions, which can omit options and crypto.

A number that is not known is None, never 0. PortfolioView money fields are None only before
the first successful sync, or (realized_today, day_pnl, day_pnl_pct) when the day's realized
P&L has never been read.
"""
import asyncio
import functools
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

import exchange_calendars
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from mytrader.config import Settings
from mytrader.db import Base, session_scope
from mytrader.models import AccountSnapshot, Position, Quote
from mytrader.portfolio.pnl import held_overnight, position_day_pnl
from mytrader.portfolio.tables import DailyBaseline, DailyPnl, HoldingsSnapshot
from mytrader.providers.base import PortfolioProvider, ProviderError, QuoteProvider
from mytrader.providers.status import StatusRegistry

log = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
ROBINHOOD = "robinhood"
ALPACA = "alpaca"


@dataclass(frozen=True)
class PositionView:
    symbol: str
    qty: Decimal
    market_value: Decimal | None  # None when there is no price; negative for a short
    price: Decimal | None
    day_pnl: Decimal | None
    total_pnl: Decimal | None
    accounts: list[str]
    price_source: Literal["alpaca", "broker", "none"]


@dataclass(frozen=True)
class PortfolioView:
    equity: Decimal | None
    buying_power: Decimal | None
    day_pnl: Decimal | None
    day_pnl_pct: Decimal | None
    realized_today: Decimal | None
    open_day_pnl: Decimal | None
    positions: list[PositionView]
    as_of: datetime | None  # newest quote, or the account time when there are no quotes
    synced_at: datetime | None
    is_stale: bool


@dataclass(frozen=True)
class _Lot:
    """One account's holding of one symbol, with a closing price if one is known."""

    account_id: str
    symbol: str
    qty: Decimal
    close: Decimal | None


@dataclass(frozen=True)
class _State:
    day: date  # the New York trading day these numbers belong to
    view: PortfolioView
    lots: list[_Lot]
    realized_failed: bool


@dataclass(frozen=True)
class _Fetched:
    accounts: list[AccountSnapshot]
    positions: list[Position]
    quotes: dict[str, Quote]
    realized: Decimal | None  # None when that call alone failed


# --- market calendar ---------------------------------------------------------------------


@functools.cache
def _xnys() -> exchange_calendars.ExchangeCalendar:
    return exchange_calendars.get_calendar("XNYS")


def _is_session(day: date) -> bool:
    return bool(_xnys().is_session(day.isoformat()))


def _ny_date(moment: datetime) -> date:
    return moment.astimezone(NY).date()


def _trading_day(moment: datetime) -> date:
    """The New York date if it is a session, else the last session before it."""
    day = _ny_date(moment).isoformat()
    return _xnys().date_to_session(day, direction="previous").date()


def _market_open(moment: datetime) -> bool:
    day = _ny_date(moment)
    if not _is_session(day):
        return False
    session = day.isoformat()
    return _xnys().session_open(session) <= moment < _xnys().session_close(session)


def _ny_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, NY)
    return start, datetime.combine(day + timedelta(days=1), time.min, NY)


# --- JSON: Decimals as strings, timestamps as ISO 8601 -----------------------------------


def _encode(value: Any) -> str:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"cannot store {type(value).__name__}")


def _dumps(payload: Any) -> str:
    return json.dumps(payload, default=_encode)


def _decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _moment(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value)


def _position_from_json(d: dict) -> PositionView:
    return PositionView(
        symbol=d["symbol"],
        qty=Decimal(d["qty"]),
        market_value=_decimal(d["market_value"]),
        price=_decimal(d["price"]),
        day_pnl=_decimal(d["day_pnl"]),
        total_pnl=_decimal(d["total_pnl"]),
        accounts=d["accounts"],
        price_source=d["price_source"],
    )


def _view_from_json(d: dict) -> PortfolioView:
    return PortfolioView(
        equity=_decimal(d["equity"]),
        buying_power=_decimal(d["buying_power"]),
        day_pnl=_decimal(d["day_pnl"]),
        day_pnl_pct=_decimal(d["day_pnl_pct"]),
        realized_today=_decimal(d["realized_today"]),
        open_day_pnl=_decimal(d["open_day_pnl"]),
        positions=[_position_from_json(p) for p in d["positions"]],
        as_of=_moment(d["as_of"]),
        synced_at=_moment(d["synced_at"]),
        is_stale=d["is_stale"],
    )


def _lots_to_json(lots: list[_Lot]) -> list[dict]:
    return [asdict(lot) for lot in lots]


def _lots_from_json(items: list[dict]) -> list[_Lot]:
    return [
        _Lot(i["account_id"], i["symbol"], Decimal(i["qty"]), _decimal(i["close"])) for i in items
    ]


def _state_from_json(text: str) -> _State:
    d = json.loads(text)
    return _State(
        day=date.fromisoformat(d["day"]),
        view=_view_from_json(d["view"]),
        lots=_lots_from_json(d["lots"]),
        realized_failed=d["realized_failed"],
    )


def _state_to_json(state: _State) -> str:
    return _dumps(
        {
            "day": state.day,
            "view": asdict(state.view),
            "lots": _lots_to_json(state.lots),
            "realized_failed": state.realized_failed,
        }
    )


# --- valuation ---------------------------------------------------------------------------


def _lot_day_pnl(
    position: Position, prior: _Lot | None, price: Decimal, quote: Quote | None
) -> Decimal | None:
    prior_qty = prior.qty if prior else Decimal("0")
    prior_close = quote.prior_close if quote else (prior.close if prior else None)
    if prior_close is None:
        if held_overnight(position.qty, prior_qty) > 0:
            return None
        prior_close = Decimal("0")  # no overnight shares, so position_day_pnl never reads it
    return position_day_pnl(position.qty, prior_qty, price, prior_close, position.avg_cost)


def _position_view(
    symbol: str,
    lots: list[Position],
    quote: Quote | None,
    prior: dict[tuple[str, str], _Lot],
) -> PositionView:
    broker_price = next((p.broker_price for p in lots if p.broker_price is not None), None)
    qty = sum((p.qty for p in lots), Decimal("0"))
    accounts = sorted({p.account_id for p in lots})
    if quote is not None:
        price, source = quote.price, "alpaca"
    elif broker_price is not None:
        price, source = broker_price, "broker"
    else:
        log.warning("No price for %s; leaving it out of market value", symbol)
        return PositionView(symbol, qty, None, None, None, None, accounts, "none")
    day_parts = [_lot_day_pnl(p, prior.get((p.account_id, symbol)), price, quote) for p in lots]
    return PositionView(
        symbol=symbol,
        qty=qty,
        market_value=qty * price,
        price=price,
        day_pnl=None if None in day_parts else sum(day_parts, Decimal("0")),
        total_pnl=sum((p.qty * (price - p.avg_cost) for p in lots), Decimal("0")),
        accounts=accounts,
        price_source=source,
    )


def _position_views(
    positions: list[Position], quotes: dict[str, Quote], prior: list[_Lot]
) -> list[PositionView]:
    prior_by_lot = {(lot.account_id, lot.symbol): lot for lot in prior}
    by_symbol: dict[str, list[Position]] = {}
    for p in positions:
        by_symbol.setdefault(p.symbol, []).append(p)
    return [
        _position_view(symbol, by_symbol[symbol], quotes.get(symbol), prior_by_lot)
        for symbol in sorted(by_symbol)
    ]


class PortfolioService:
    def __init__(
        self,
        engine: Engine,
        portfolio_provider: PortfolioProvider,
        quote_provider: QuoteProvider,
        status: StatusRegistry,
        settings: Settings,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._engine = engine
        self._portfolio = portfolio_provider
        self._quotes = quote_provider
        self._status = status
        self._stale_after = timedelta(seconds=settings.market.stale_after_seconds)
        self._clock = clock
        self._lock = asyncio.Lock()
        Base.metadata.create_all(
            engine,
            tables=[t.__table__ for t in (DailyBaseline, HoldingsSnapshot, DailyPnl)],
        )
        self._state = self._load_state()

    def view(self) -> PortfolioView:
        """The last good numbers, with staleness worked out for the current time."""
        now = self._clock()
        if self._state is None:
            return PortfolioView(
                None, None, None, None, None, None, [], None, None, _market_open(now)
            )
        return replace(self._state.view, is_stale=self._is_stale(self._state, now))

    async def sync(self) -> PortfolioView:
        """Refresh from the providers. A failed sync changes nothing but the source status."""
        async with self._lock:
            started = self._clock()
            day = _trading_day(started)
            fetched = await self._fetch(day)
            if fetched is None:
                return self.view()
            # Quotes on a closed day have price == prior close, so recomputing would erase the
            # last session's P&L. Keep it; a first run has nothing to keep.
            if self._state is not None and not _is_session(_ny_date(started)):
                return self.view()
            self._apply(fetched, day, _is_session(_ny_date(started)))
            return self.view()

    def close_day(self, day: date) -> None:
        """Record a trading day's result and closing lots from its last successful sync.

        Safe to repeat. Does nothing if that day has no baseline or no sync.
        """
        if not _is_session(day):
            return
        start, end = _ny_day_bounds(day)
        in_day = (HoldingsSnapshot.ts >= start, HoldingsSnapshot.ts < end)
        with session_scope(self._engine) as session:
            baseline = session.get(DailyBaseline, day)
            last_sync = session.scalars(
                select(HoldingsSnapshot)
                .where(HoldingsSnapshot.kind == "sync", *in_day)
                .order_by(HoldingsSnapshot.ts.desc(), HoldingsSnapshot.id.desc())
                .limit(1)
            ).first()
            if baseline is None or last_sync is None:
                log.warning("Cannot close %s: no successful sync that day", day)
                return
            state = _state_from_json(last_sync.payload_json)
            session.execute(
                delete(HoldingsSnapshot).where(HoldingsSnapshot.kind == "close", *in_day)
            )
            session.add(
                HoldingsSnapshot(
                    ts=last_sync.ts,
                    kind="close",
                    payload_json=_dumps({"day": day, "lots": _lots_to_json(state.lots)}),
                )
            )
            if state.view.day_pnl is None:
                log.warning("Not recording P&L for %s: realized P&L was never read", day)
                return
            session.merge(
                DailyPnl(
                    day=day,
                    pnl=state.view.day_pnl,
                    pct=state.view.day_pnl_pct,
                    equity_start=baseline.equity,
                )
            )

    async def _fetch(self, day: date) -> _Fetched | None:
        """Read both sources. Any provider exception is a failed sync, whatever its type."""
        try:
            accounts = await self._portfolio.get_accounts()
            if not accounts:
                raise ProviderError("Robinhood returned no accounts")
            positions = [p for p in await self._portfolio.get_positions() if p.qty != 0]
        except Exception as exc:  # noqa: BLE001 - includes ToolNotAllowed, not a ProviderError
            self._status.failed(ROBINHOOD, exc)
            return None
        realized = None
        try:
            realized = await self._portfolio.get_realized_pnl(day)
            self._status.ok(ROBINHOOD)
        except Exception as exc:  # noqa: BLE001
            self._status.failed(ROBINHOOD, exc)
        try:
            quotes = await self._quotes.get_quotes(sorted({p.symbol for p in positions}))
            self._status.ok(ALPACA)
        except Exception as exc:  # noqa: BLE001
            self._status.failed(ALPACA, exc)
            return None
        return _Fetched(accounts, positions, quotes, realized)

    def _apply(self, fetched: _Fetched, day: date, is_session: bool) -> None:
        equity = sum((a.equity for a in fetched.accounts), Decimal("0"))
        buying_power = sum((a.buying_power for a in fetched.accounts), Decimal("0"))
        realized = fetched.realized
        if realized is None and self._state is not None and self._state.day == day:
            realized = self._state.view.realized_today
        with session_scope(self._engine) as session:
            baseline_equity, prior = self._baseline(session, day, equity, fetched, is_session)
            positions = _position_views(fetched.positions, fetched.quotes, prior)
            open_day_pnl = sum(
                (p.day_pnl for p in positions if p.day_pnl is not None), Decimal("0")
            )
            day_pnl = None if realized is None else realized + open_day_pnl
            if day_pnl is None:
                day_pnl_pct = None
            elif baseline_equity:
                day_pnl_pct = day_pnl / baseline_equity * 100
            else:
                day_pnl_pct = Decimal("0")
            synced_at = self._clock()
            as_of = max(
                (q.ts for q in fetched.quotes.values()),
                default=max(a.as_of for a in fetched.accounts),
            )
            view = PortfolioView(
                equity=equity,
                buying_power=buying_power,
                day_pnl=day_pnl,
                day_pnl_pct=day_pnl_pct,
                realized_today=realized,
                open_day_pnl=open_day_pnl,
                positions=positions,
                as_of=as_of,
                synced_at=synced_at,
                is_stale=False,
            )
            prices = {p.symbol: p.price for p in positions}
            lots = [
                _Lot(p.account_id, p.symbol, p.qty, prices[p.symbol]) for p in fetched.positions
            ]
            state = _State(day, view, lots, realized_failed=fetched.realized is None)
            session.add(
                HoldingsSnapshot(ts=synced_at, kind="sync", payload_json=_state_to_json(state))
            )
        self._state = state

    def _baseline(
        self, session: Session, day: date, equity: Decimal, fetched: _Fetched, is_session: bool
    ) -> tuple[Decimal | None, list[_Lot]]:
        """The day's baseline equity and prior lots, storing them on a session's first sync."""
        row = session.get(DailyBaseline, day)
        if row is not None:
            return row.equity, _lots_from_json(json.loads(row.positions_json))
        closing = session.scalars(
            select(HoldingsSnapshot)
            .where(HoldingsSnapshot.kind == "close")
            .order_by(HoldingsSnapshot.ts.desc(), HoldingsSnapshot.id.desc())
            .limit(1)
        ).first()
        if closing is not None:
            stored = json.loads(closing.payload_json)
            prior = _lots_from_json(stored["lots"])
            expected = _xnys().previous_session(day.isoformat()).date()
            if date.fromisoformat(stored["day"]) < expected:
                log.warning(
                    "Last closing state is from %s, before %s: positions opened in between "
                    "will be treated as opened today",
                    stored["day"],
                    expected,
                )
        else:
            # First run: every position counts as held overnight, so day one shows day moves.
            prior = [
                _Lot(
                    p.account_id,
                    p.symbol,
                    p.qty,
                    q.prior_close if (q := fetched.quotes.get(p.symbol)) else None,
                )
                for p in fetched.positions
            ]
        if not is_session:
            return None, prior
        session.add(
            DailyBaseline(day=day, equity=equity, positions_json=_dumps(_lots_to_json(prior)))
        )
        return equity, prior

    def _is_stale(self, state: _State, now: datetime) -> bool:
        if not _market_open(now):
            return False
        return (
            state.realized_failed
            or now - state.view.as_of > self._stale_after
            or now - state.view.synced_at > self._stale_after
        )

    def _load_state(self) -> _State | None:
        with session_scope(self._engine) as session:
            row = session.scalars(
                select(HoldingsSnapshot)
                .where(HoldingsSnapshot.kind == "sync")
                .order_by(HoldingsSnapshot.ts.desc(), HoldingsSnapshot.id.desc())
                .limit(1)
            ).first()
            return _state_from_json(row.payload_json) if row is not None else None
