"""Portfolio view and day P&L.

Day P&L never comes from a change in equity, so deposits and withdrawals do not count. It is

    day_pnl = realized_broker + carry + sum_now q*(P - a) - sum_prior p*(C - a0)

with q, P, a the current quantity, price and average cost, and p, C, a0 the baseline quantity,
prior close and baseline average cost. The broker measures realized P&L from cost; the last term
takes out the gain already earned before today, on shares sold today as well as shares still
held. Baseline lots are the holdings at the last sync of an earlier session, so carry is the
realized P&L booked after that sync and before today: it keeps realized P&L and lots covering
the same window, and a sale the app did not see lands on the next day. Equity comes from the
broker and is never summed from positions, which can omit options and crypto.

A number that is not known is None, never 0. When a missing input could make day_pnl badly
wrong it is None; when it only loses a day move, day_pnl stays and day_pnl_complete is False.
"""
import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from mytrader.config import Settings
from mytrader.db import Base, session_scope
from mytrader.models import AccountSnapshot, Position, Quote
from mytrader.portfolio.calendar import is_market_open as _market_open
from mytrader.portfolio.calendar import xnys
from mytrader.portfolio.pnl import held_overnight, position_day_pnl
from mytrader.portfolio.tables import DailyBaseline, DailyPnl, HoldingsSnapshot
from mytrader.providers.base import PortfolioProvider, ProviderError, QuoteProvider
from mytrader.providers.status import StatusRegistry

log = logging.getLogger(__name__)
_logged_no_price: set[str] = set()

NY = ZoneInfo("America/New_York")
ROBINHOOD = "robinhood"
ALPACA = "alpaca"
CLOSED = "close"
CLOSED_PENDING = "close_pending"  # closing lots saved; realized P&L still to be read
Basis = Literal["closing", "first_run", "approximate"]


@dataclass(frozen=True)
class PositionLot:
    """One account's share of a position, so a view can count only the accounts you pick."""

    account: str
    qty: Decimal
    market_value: Decimal | None
    day_pnl: Decimal | None
    total_pnl: Decimal | None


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
    by_account: list[PositionLot] = field(default_factory=list)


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
    trading_day: date  # the New York trading day these numbers belong to
    baseline_equity: Decimal | None
    realized_broker: Decimal | None  # as the broker reports it, measured from cost
    realized_failed: bool  # the last sync could not read realized P&L
    unpriced_symbols: list[str]  # held symbols with no price at all
    day_pnl_complete: bool  # False when day_pnl leaves something out or rests on an estimate
    baseline_approximate: bool  # no closing state for the prior session; positions assumed held


@dataclass(frozen=True)
class _Lot:
    """One account's holding of one symbol, with a closing price if one is known."""

    account_id: str
    symbol: str
    qty: Decimal
    avg_cost: Decimal
    close: Decimal | None


@dataclass(frozen=True)
class _State:
    view: PortfolioView
    lots: list[_Lot]
    read_lots: list[_Lot] | None  # holdings at the day's last good read of realized P&L
    realized_at_lots: Decimal | None  # realized P&L known to match lots
    market_move: Decimal | None  # day_pnl without realized P&L; None when it cannot be trusted
    move_complete: bool  # every symbol could be valued


@dataclass(frozen=True)
class _Fetched:
    accounts: list[AccountSnapshot]
    positions: list[Position]
    quotes: dict[str, Quote]
    realized: Decimal | None  # None when that call alone failed


@dataclass(frozen=True)
class _Baseline:
    equity: Decimal | None
    basis: Basis
    lots: list[_Lot]
    carry: Decimal | None  # None until it has been read


@dataclass(frozen=True)
class _Live:
    """What a tick needs to reprice the view. In memory only: close_day reads sync snapshots,
    so after a restart ticks wait for the first sync."""

    day: date
    positions: list[Position]
    quotes: dict[str, Quote]
    baseline: _Baseline
    account_time: datetime


# --- market calendar ---------------------------------------------------------------------


_xnys = xnys


def _is_session(day: date) -> bool:
    return bool(_xnys().is_session(day.isoformat()))


def _ny_date(moment: datetime) -> date:
    return moment.astimezone(NY).date()


def _trading_day(moment: datetime) -> date:
    """The New York date if it is a session, else the last session before it."""
    day = _ny_date(moment).isoformat()
    return _xnys().date_to_session(day, direction="previous").date()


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
        by_account=[
            PositionLot(l["account"], Decimal(l["qty"]), _decimal(l["market_value"]), _decimal(l["day_pnl"]), _decimal(l["total_pnl"]))
            for l in d.get("by_account", [])
        ],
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
        trading_day=date.fromisoformat(d["trading_day"]),
        baseline_equity=_decimal(d["baseline_equity"]),
        realized_broker=_decimal(d["realized_broker"]),
        realized_failed=d["realized_failed"],
        unpriced_symbols=d["unpriced_symbols"],
        day_pnl_complete=d["day_pnl_complete"],
        baseline_approximate=d["baseline_approximate"],
    )


def _lots_to_json(lots: list[_Lot]) -> list[dict]:
    return [asdict(lot) for lot in lots]


def _lots_from_json(items: list[dict]) -> list[_Lot]:
    return [
        _Lot(
            i["account_id"],
            i["symbol"],
            Decimal(i["qty"]),
            Decimal(i["avg_cost"]),
            _decimal(i["close"]),
        )
        for i in items
    ]


def _state_from_json(text: str) -> _State:
    d = json.loads(text)
    return _State(
        view=_view_from_json(d["view"]),
        lots=_lots_from_json(d["lots"]),
        read_lots=None if d["read_lots"] is None else _lots_from_json(d["read_lots"]),
        realized_at_lots=_decimal(d["realized_at_lots"]),
        market_move=_decimal(d["market_move"]),
        move_complete=d["move_complete"],
    )


def _state_to_json(state: _State) -> str:
    return _dumps(
        {
            "view": asdict(state.view),
            "lots": _lots_to_json(state.lots),
            "read_lots": None if state.read_lots is None else _lots_to_json(state.read_lots),
            "realized_at_lots": state.realized_at_lots,
            "market_move": state.market_move,
            "move_complete": state.move_complete,
        }
    )


def _baseline_to_json(
    basis: Basis, lots: list[_Lot], carry: Decimal | None, carry_from: date | None
) -> str:
    return _dumps(
        {"basis": basis, "lots": _lots_to_json(lots), "carry": carry, "carry_from": carry_from}
    )


# --- valuation ---------------------------------------------------------------------------


def _newer_price(known: Quote | None, tick: Quote) -> Quote:
    """The tick's price on the sync's prior close, which is the fresher of the two."""
    return tick if known is None else replace(known, price=tick.price, ts=tick.ts)


def _prior_close(lot: _Lot, quote: Quote | None) -> Decimal | None:
    return quote.prior_close if quote else lot.close


def _added_cost(position: Position, prior: _Lot | None) -> Decimal:
    """What today's added shares cost, taken out of the broker's blended average."""
    if prior is None or position.qty * prior.qty <= 0 or abs(position.qty) <= abs(prior.qty):
        return position.avg_cost
    paid = position.qty * position.avg_cost - prior.qty * prior.avg_cost
    return paid / (position.qty - prior.qty)


def _lot_day_pnl(
    position: Position, prior: _Lot | None, price: Decimal, quote: Quote | None
) -> Decimal | None:
    prior_qty = prior.qty if prior else Decimal("0")
    prior_close = _prior_close(prior, quote) if prior else None
    if prior_close is None:
        if held_overnight(position.qty, prior_qty) > 0:
            return None
        prior_close = quote.prior_close if quote else Decimal("0")  # no overnight shares to use it
    cost = _added_cost(position, prior)
    return position_day_pnl(position.qty, prior_qty, price, prior_close, cost)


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
        if symbol not in _logged_no_price:  # this runs on every tick
            _logged_no_price.add(symbol)
            log.warning("No price for %s; leaving it out of market value", symbol)
        return PositionView(symbol, qty, None, None, None, None, accounts, "none",
                            [PositionLot(p.account_id, p.qty, None, None, None) for p in lots])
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
        by_account=[
            PositionLot(p.account_id, p.qty, p.qty * price, day, p.qty * (price - p.avg_cost))
            for p, day in zip(lots, day_parts)
        ],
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


def _holdings(lots: list[Position] | list[_Lot]) -> set[tuple[str, str, Decimal, Decimal]]:
    return {(lot.account_id, lot.symbol, lot.qty, lot.avg_cost) for lot in lots}


def _sale_unread(
    realized: Decimal | None,
    carry: Decimal | None,
    prior: list[_Lot],
    now: list[Position] | list[_Lot],
) -> bool:
    """Whether a realized figure of exactly 0 cannot be right: a baseline lot was sold down, closed
    or flipped, and no carry books it. An empty broker reply reads as 0, and taking it here would
    show the sale as a loss of the gain already earned. A sale exactly at cost looks the same."""
    if realized != 0 or carry != 0:
        return False
    held = {(p.account_id, p.symbol): p.qty for p in now}
    for lot in prior:
        qty = held.get((lot.account_id, lot.symbol), Decimal("0"))
        if qty * lot.qty <= 0 or abs(qty) < abs(lot.qty):
            return True
    return False


def _market_move(
    positions: list[Position],
    views: list[PositionView],
    prior: list[_Lot],
    quotes: dict[str, Quote],
) -> tuple[Decimal | None, bool]:
    """sum_now q*(P - a) - sum_prior p*(C - a0), and whether every symbol could be valued.

    With no P, the symbol is held flat at C. With no C, an unchanged symbol is left out, losing
    only its day move; a changed one would leave realized P&L unmatched, so the sum is None.
    With neither, the shares were opened today and carry no earlier gain, so they are left out.
    """
    prices = {v.symbol: v.price for v in views}
    move, complete = Decimal("0"), True
    for symbol in sorted({p.symbol for p in positions} | {lot.symbol for lot in prior}):
        now = [p for p in positions if p.symbol == symbol]
        lots = [lot for lot in prior if lot.symbol == symbol]
        closes = [_prior_close(lot, quotes.get(symbol)) for lot in lots]
        price = prices.get(symbol)
        if now and price is None and not lots:
            complete = False
            continue
        if None in closes:
            if _holdings(now) != _holdings(lots):
                return None, False
            complete = False
            continue
        if now and price is None:
            price = closes[0]
            complete = False
        move -= sum((lot.qty * (c - lot.avg_cost) for lot, c in zip(lots, closes)), Decimal("0"))
        move += sum((p.qty * (price - p.avg_cost) for p in now), Decimal("0"))
    return move, complete


def _day_pct(day_pnl: Decimal | None, baseline_equity: Decimal | None) -> Decimal | None:
    if day_pnl is None:
        return None
    if baseline_equity:
        return day_pnl / baseline_equity * 100
    return Decimal("0") if day_pnl == 0 else None


def _open_day_pnl(views: list[PositionView], day_pnl_complete: bool) -> Decimal | None:
    """The sum of the rows' day P&L. With a row unknown it is a partial total, shown only while
    day_pnl_complete flags it; with no row known it is unknown. No rows at all is a true zero."""
    known = [p.day_pnl for p in views if p.day_pnl is not None]
    if len(known) < len(views) and (not known or day_pnl_complete):
        return None
    return sum(known, Decimal("0"))


def _is_complete(move_complete: bool, basis: Basis, realized: Decimal) -> bool:
    """Realized P&L on a first-run baseline cannot be split from gains before today."""
    return move_complete and basis != "approximate" and not (basis == "first_run" and realized)


def _price(
    positions: list[Position],
    quotes: dict[str, Quote],
    baseline: _Baseline,
    realized: Decimal | None,
    realized_at_lots: Decimal | None,
    realized_failed: bool,
    account_time: datetime,
) -> tuple[dict[str, Any], Decimal | None, bool]:
    """The view fields that move with price, then market_move and move_complete. A sync and a
    tick both come through here, so the two cannot disagree."""
    views = _position_views(positions, quotes, baseline.lots)
    market_move, move_complete = _market_move(positions, views, baseline.lots, quotes)
    known = (realized_at_lots, baseline.carry, market_move)
    day_pnl = None if None in known else sum(known)
    complete = (
        day_pnl is not None
        and not realized_failed
        and _is_complete(move_complete, baseline.basis, realized)
    )
    open_day_pnl = _open_day_pnl(views, complete)
    fields = {
        "day_pnl": day_pnl,
        "day_pnl_pct": _day_pct(day_pnl, baseline.equity),
        "realized_today": None if None in (day_pnl, open_day_pnl) else day_pnl - open_day_pnl,
        "open_day_pnl": open_day_pnl,
        "positions": views,
        "as_of": max((q.ts for q in quotes.values()), default=account_time),
        "unpriced_symbols": [p.symbol for p in views if p.price is None],
        "day_pnl_complete": complete,
    }
    return fields, market_move, move_complete


def _closed_day_rows(views: list[PositionView], last: list[PositionView]) -> list[PositionView]:
    """Fresh rows with the last session's day P&L, on holdings that have not changed since.

    A lot's share is the symbol's day P&L split by shares: every share moved from the same close.
    """
    kept = {(p.symbol, p.qty): p.day_pnl for p in last}
    rows = []
    for v in views:
        day = kept.get((v.symbol, v.qty))
        lots = [
            replace(l, day_pnl=None if day is None or not v.qty else day * l.qty / v.qty)
            for l in v.by_account
        ]
        rows.append(replace(v, day_pnl=day, by_account=lots))
    return rows


def _first_run_lots(fetched: _Fetched) -> list[_Lot]:
    """Every position counts as held overnight, so the day shows normal day moves."""
    lots = []
    for p in fetched.positions:
        quote = fetched.quotes.get(p.symbol)
        close = quote.prior_close if quote else None
        lots.append(_Lot(p.account_id, p.symbol, p.qty, p.avg_cost, close))
    return lots


def _record_day(
    session: Session,
    day: date,
    baseline: DailyBaseline,
    realized: Decimal,
    carry: Decimal,
    market_move: Decimal,
    move_complete: bool,
) -> None:
    pnl = realized + carry + market_move
    basis = json.loads(baseline.positions_json)["basis"]
    session.merge(
        DailyPnl(
            day=day,
            pnl=pnl,
            pct=_day_pct(pnl, baseline.equity),
            equity_start=baseline.equity,
            complete=_is_complete(move_complete, basis, realized),
        )
    )


def _closing_row(session: Session, day: date) -> HoldingsSnapshot | None:
    start, end = _ny_day_bounds(day)
    return session.scalars(
        select(HoldingsSnapshot).where(
            HoldingsSnapshot.kind.in_((CLOSED, CLOSED_PENDING)),
            HoldingsSnapshot.ts >= start,
            HoldingsSnapshot.ts < end,
        )
    ).first()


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
        self._ignored = set(settings.market.ignored_symbols)
        self._clock = clock
        self._lock = asyncio.Lock()
        Base.metadata.create_all(
            engine,
            tables=[t.__table__ for t in (DailyBaseline, HoldingsSnapshot, DailyPnl)],
        )
        self._state = self._load_state()
        self._live: _Live | None = None
        self._ticks: dict[str, Quote] = {}  # the newest streamed quote per symbol
        self.last_sync_ok = False  # whether the last sync() read its sources
        self.last_accounts: list[AccountSnapshot] = []
        self.last_realized_by_account: dict[str, Decimal] | None = None

    def lots(self) -> list[tuple[str, str, Decimal, Decimal, Decimal | None]]:
        """Holdings per account: (account, symbol, qty, average cost, latest price)."""
        return [(l.account_id, l.symbol, l.qty, l.avg_cost, l.close) for l in (self._state.lots if self._state else [])]

    def view(self) -> PortfolioView:
        """The last good numbers, with staleness worked out for the current time."""
        now = self._clock()
        if self._state is None:
            return PortfolioView(
                equity=None,
                buying_power=None,
                day_pnl=None,
                day_pnl_pct=None,
                realized_today=None,
                open_day_pnl=None,
                positions=[],
                as_of=None,
                synced_at=None,
                is_stale=_market_open(now),
                trading_day=_trading_day(now),
                baseline_equity=None,
                realized_broker=None,
                realized_failed=False,
                unpriced_symbols=[],
                day_pnl_complete=False,
                baseline_approximate=False,
            )
        return replace(self._state.view, is_stale=self._is_stale(self._state, now))

    async def sync(self) -> PortfolioView:
        """Refresh from the providers. A failed sync changes nothing but the source status."""
        async with self._lock:
            started = self._clock()
            day = _trading_day(started)
            fetched = await self._fetch(day)
            self.last_sync_ok = fetched is not None
            if fetched is None:
                return self.view()
            is_session = _is_session(_ny_date(started))
            if is_session:
                self._ensure_baseline(day, fetched)
            await self._finish_pending_closes()
            if is_session:
                await self._fill_carry(day)
            # No await from here to the end of _apply, so no tick can slip in between.
            if is_session:
                self._apply(self._with_ticks(fetched, day), day)
            else:
                self._apply_closed(self._with_ticks(fetched, day), day)
            return self.view()

    def apply_tick(self, quote: Quote) -> bool:
        """Reprice the view from a streamed quote. True if the view changed.

        Runs on the event loop, never in a thread. Moves as_of but not synced_at: only a sync
        confirms holdings, and only a sync's numbers are saved.
        """
        newest = self._ticks.get(quote.symbol)
        if (newest is not None and quote.ts <= newest.ts) or not _market_open(quote.ts):
            return False
        self._ticks[quote.symbol] = quote
        live, state = self._live, self._state
        if live is None or state is None or live.day != _trading_day(quote.ts):
            return False
        held = {p.symbol for p in live.positions} | {lot.symbol for lot in live.baseline.lots}
        known = live.quotes.get(quote.symbol)
        if quote.symbol not in held or (known is not None and quote.ts <= known.ts):
            return False
        quotes = {**live.quotes, quote.symbol: _newer_price(known, quote)}
        view = state.view
        fields, _, _ = _price(
            live.positions, quotes, live.baseline, view.realized_broker, state.realized_at_lots,
            view.realized_failed, live.account_time,
        )
        self._live = replace(live, quotes=quotes)
        self._state = replace(state, view=replace(view, **fields))
        return True

    def _with_ticks(self, fetched: _Fetched, day: date) -> _Fetched:
        """A sync's prices can be older than the stream's, so the newest wins for each symbol."""
        self._ticks = {s: q for s, q in self._ticks.items() if _trading_day(q.ts) == day}
        wanted = {p.symbol for p in fetched.positions} | self._prior_symbols(day)
        quotes = dict(fetched.quotes)
        for symbol, tick in self._ticks.items():
            known = quotes.get(symbol)
            if symbol in wanted and (known is None or tick.ts > known.ts):
                quotes[symbol] = _newer_price(known, tick)
        return replace(fetched, quotes=quotes)

    def close_day(self, day: date) -> None:
        """Record a trading day's result and closing lots from its last successful sync.

        Safe to repeat. Does nothing if that day has no baseline or no sync. If realized P&L was
        failing, the lots are saved and the result waits for a sync that can read it.
        """
        if not _is_session(day):
            return
        with session_scope(self._engine) as session:
            if not self._close(session, day):
                log.warning("Cannot close %s: no successful sync that day", day)

    def _close(self, session: Session, day: date) -> bool:
        start, end = _ny_day_bounds(day)
        in_day = (HoldingsSnapshot.ts >= start, HoldingsSnapshot.ts < end)
        baseline = session.get(DailyBaseline, day)
        last_sync = session.scalars(
            select(HoldingsSnapshot)
            .where(HoldingsSnapshot.kind == "sync", *in_day)
            .order_by(HoldingsSnapshot.ts.desc(), HoldingsSnapshot.id.desc())
            .limit(1)
        ).first()
        if baseline is None or last_sync is None:
            return False
        state = _state_from_json(last_sync.payload_json)
        pending = state.view.realized_failed
        # Moves after this sync are in no day's number: the next prior close already has them.
        reached_close = last_sync.ts >= _xnys().session_close(day.isoformat()) - self._stale_after
        move_complete = state.move_complete and reached_close
        session.execute(
            delete(HoldingsSnapshot).where(
                HoldingsSnapshot.kind.in_((CLOSED, CLOSED_PENDING)), *in_day
            )
        )
        session.add(
            HoldingsSnapshot(
                ts=last_sync.ts,
                kind=CLOSED_PENDING if pending else CLOSED,
                payload_json=_dumps(
                    {
                        "day": day,
                        "lots": _lots_to_json(state.lots),
                        "realized": state.realized_at_lots,
                        "unmatched": False,
                        "market_move": state.market_move,
                        "move_complete": move_complete,
                    }
                ),
            )
        )
        if not pending and state.market_move is not None:
            _record_day(
                session,
                day,
                baseline,
                state.realized_at_lots,
                Decimal(json.loads(baseline.positions_json)["carry"]),
                state.market_move,
                move_complete,
            )
            return True
        log.warning("Holding back the result for %s: it cannot be final yet", day)
        recorded = session.get(DailyPnl, day)
        if recorded is not None:
            recorded.complete = False
        return True

    async def _finish_pending_closes(self) -> None:
        with session_scope(self._engine) as session:
            rows = session.scalars(
                select(HoldingsSnapshot).where(HoldingsSnapshot.kind == CLOSED_PENDING)
            ).all()
            days = {row.id: date.fromisoformat(json.loads(row.payload_json)["day"]) for row in rows}
        for row_id, day in sorted(days.items(), key=lambda item: item[1]):
            await self._fill_carry(day)
            try:
                realized = await self._portfolio.get_realized_pnl(day)
            except Exception as exc:  # noqa: BLE001 - same boundary as _fetch
                self._status.failed(ROBINHOOD, exc)
                continue
            with session_scope(self._engine) as session:
                row = session.get(HoldingsSnapshot, row_id)
                baseline = session.get(DailyBaseline, day)
                if row is None or row.kind != CLOSED_PENDING or baseline is None:
                    continue  # closed again while the read was in flight
                carry = json.loads(baseline.positions_json)["carry"]
                if carry is None:
                    continue
                stored = json.loads(row.payload_json)
                if stored["realized"] is None:
                    lots = _lots_from_json(json.loads(baseline.positions_json)["lots"])
                    unread = _sale_unread(
                        realized, Decimal(carry), lots, _lots_from_json(stored["lots"])
                    )
                    if unread and _trading_day(self._clock()) == day:
                        continue  # a real figure may still come; the next session cannot wait
                    # No read matched the lots, so this one has to. A sale after the lots would
                    # sit in this day and offset in the next: flag both.
                    stored.update(realized=str(realized), unmatched=True, move_complete=False)
                    if unread:
                        stored["market_move"] = None  # the day stays unknown, not a false loss
                    row.payload_json = json.dumps(stored)
                if stored["market_move"] is not None:
                    _record_day(
                        session,
                        day,
                        baseline,
                        Decimal(stored["realized"]),
                        Decimal(carry),
                        Decimal(stored["market_move"]),
                        stored["move_complete"],
                    )
                row.kind = CLOSED

    async def _fill_carry(self, day: date) -> None:
        """Read the realized P&L booked after the baseline's lots and before `day`.

        Stays unread if the read fails, the closing figure is not known yet, or the read comes
        back 0 against a non-zero closing figure, which is an empty reply and not a reversal; a
        later sync retries. Only sessions are queried: other dates may have no realized P&L window.
        """
        with session_scope(self._engine) as session:
            row = session.get(DailyBaseline, day)
            if row is None:
                return
            stored = json.loads(row.positions_json)
            if stored["carry"] is not None:
                return
            close_day = date.fromisoformat(stored["carry_from"])
            closing = _closing_row(session, close_day)
            if closing is None:
                return
            closed = json.loads(closing.payload_json)
            saved = _decimal(closed["realized"])
        if saved is None:
            return
        last = _xnys().previous_session(day.isoformat())
        sessions = _xnys().sessions_in_range(close_day.isoformat(), last)
        try:
            read = [await self._portfolio.get_realized_pnl(s.date()) for s in sessions]
        except Exception as exc:  # noqa: BLE001 - same boundary as _fetch
            self._status.failed(ROBINHOOD, exc)
            return
        total = sum(read, Decimal("0"))
        if total == 0 and saved != 0:
            return
        with session_scope(self._engine) as session:
            row = session.get(DailyBaseline, day)
            if row is not None:
                stored["carry"] = str(total - saved)
                if closed["unmatched"]:
                    stored["basis"] = "approximate"
                row.positions_json = json.dumps(stored)

    async def _fetch(self, day: date) -> _Fetched | None:
        """Read both sources. Any provider exception is a failed sync, whatever its type."""
        try:
            accounts = await self._portfolio.get_accounts()
            if not accounts:
                raise ProviderError("Robinhood returned no accounts")
            positions = [
                p for p in await self._portfolio.get_positions()
                if p.qty != 0 and p.symbol not in self._ignored
            ]
        except Exception as exc:  # noqa: BLE001 - includes ToolNotAllowed, not a ProviderError
            self._status.failed(ROBINHOOD, exc)
            return None
        realized = None
        try:
            realized = await self._portfolio.get_realized_pnl(day)
            self._status.ok(ROBINHOOD)
        except Exception as exc:  # noqa: BLE001
            self._status.failed(ROBINHOOD, exc)
        held = {p.symbol for p in positions}
        try:
            quotes = await self._quotes.get_quotes(sorted(held | self._prior_symbols(day)))
            if held and not held & quotes.keys():
                raise ProviderError("Alpaca returned no quotes for any held symbol")
            self._status.ok(ALPACA)
        except Exception as exc:  # noqa: BLE001
            self._status.failed(ALPACA, exc)
            return None
        self.last_accounts = accounts
        self.last_realized_by_account = getattr(self._portfolio, "last_realized_by_account", None) if realized is not None else None
        return _Fetched(accounts, positions, quotes, realized)

    def _prior_symbols(self, day: date) -> set[str]:
        """Symbols in the day's baseline, or that will be once the first sync takes it."""
        with session_scope(self._engine) as session:
            row = session.get(DailyBaseline, day)
            if row is not None:
                return {lot["symbol"] for lot in json.loads(row.positions_json)["lots"]} - self._ignored
        return {lot.symbol for lot in self._state.lots} - self._ignored if self._state else set()

    def _apply_closed(self, fetched: _Fetched, day: date) -> None:
        """A closed day's sync: fresh balances and holdings, with P&L left as it stands.

        Quotes on a closed day have price == prior close, so recomputing would erase the last
        session's P&L. It stays with its trading_day, and the lots stay too: they are what the
        next session's baseline and prior symbols come from. A first run has no baseline, so its
        P&L is unknown.
        """
        last = self._state
        views = _position_views(fetched.positions, fetched.quotes, [])
        synced_at = self._clock()
        fresh = {
            "equity": sum((a.equity for a in fetched.accounts), Decimal("0")),
            "buying_power": sum((a.buying_power for a in fetched.accounts), Decimal("0")),
            "positions": _closed_day_rows(views, last.view.positions if last else []),
            "as_of": max(
                (q.ts for q in fetched.quotes.values()),
                default=max(a.as_of for a in fetched.accounts),
            ),
            "synced_at": synced_at,
            "is_stale": False,
            "unpriced_symbols": [p.symbol for p in views if p.price is None],
        }
        if last is not None:
            state = replace(last, view=replace(last.view, **fresh))
        else:
            view = PortfolioView(
                day_pnl=None,
                day_pnl_pct=None,
                realized_today=None,
                open_day_pnl=None,
                trading_day=day,
                baseline_equity=None,
                realized_broker=fetched.realized,
                realized_failed=fetched.realized is None,
                day_pnl_complete=False,
                baseline_approximate=False,
                **fresh,
            )
            state = _State(view, _first_run_lots(fetched), None, None, None, False)
        with session_scope(self._engine) as session:
            session.add(
                HoldingsSnapshot(ts=synced_at, kind="sync", payload_json=_state_to_json(state))
            )
        self._state = state

    def _apply(self, fetched: _Fetched, day: date) -> None:
        equity = sum((a.equity for a in fetched.accounts), Decimal("0"))
        buying_power = sum((a.buying_power for a in fetched.accounts), Decimal("0"))
        last = self._state if self._state and self._state.view.trading_day == day else None
        with session_scope(self._engine) as session:
            baseline = self._baseline(session, day)
            read = fetched.realized is not None and not _sale_unread(
                fetched.realized, baseline.carry, baseline.lots, fetched.positions
            )
            realized = fetched.realized if read else (last.view.realized_broker if last else None)
            prior_read = None if read else (last.read_lots if last else None)
            # Holdings changed while realized P&L was down, so the old figure no longer fits.
            matched = read or (
                prior_read is not None and _holdings(prior_read) == _holdings(fetched.positions)
            )
            realized_at_lots = realized if matched else None
            realized_failed = not read or baseline.carry is None
            account_time = max(a.as_of for a in fetched.accounts)
            fields, market_move, move_complete = _price(
                fetched.positions, fetched.quotes, baseline, realized, realized_at_lots,
                realized_failed, account_time,
            )
            prices = {p.symbol: p.price for p in fields["positions"]}
            lots = [
                _Lot(p.account_id, p.symbol, p.qty, p.avg_cost, prices[p.symbol])
                for p in fetched.positions
            ]
            read_lots = lots if read else prior_read
            synced_at = self._clock()
            view = PortfolioView(
                equity=equity,
                buying_power=buying_power,
                synced_at=synced_at,
                is_stale=False,
                trading_day=day,
                baseline_equity=baseline.equity,
                realized_broker=realized,
                realized_failed=realized_failed,
                baseline_approximate=baseline.basis == "approximate",
                **fields,
            )
            state = _State(view, lots, read_lots, realized_at_lots, market_move, move_complete)
            session.add(
                HoldingsSnapshot(ts=synced_at, kind="sync", payload_json=_state_to_json(state))
            )
        self._state = state
        self._live = _Live(day, fetched.positions, fetched.quotes, baseline, account_time)

    def _baseline(self, session: Session, day: date) -> _Baseline:
        row = session.get(DailyBaseline, day)
        stored = json.loads(row.positions_json)
        return _Baseline(
            row.equity, stored["basis"], self._kept(_lots_from_json(stored["lots"])), _decimal(stored["carry"])
        )

    def _kept(self, lots: list[_Lot]) -> list[_Lot]:
        """Stored lots may hold a symbol ignored since they were saved."""
        return [lot for lot in lots if lot.symbol not in self._ignored]

    def _ensure_baseline(self, day: date, fetched: _Fetched) -> None:
        """Take the day's baseline on a session's first sync, closing the last session if needed."""
        with session_scope(self._engine) as session:
            if session.get(DailyBaseline, day) is not None:
                return
            equity = sum((a.equity for a in fetched.accounts), Decimal("0"))
            last_day = session.scalar(
                select(DailyBaseline.day)
                .where(DailyBaseline.day < day)
                .order_by(DailyBaseline.day.desc())
                .limit(1)
            )
            closing = None
            if last_day is not None:
                closing = _closing_row(session, last_day)
                if closing is None and self._close(session, last_day):
                    closing = _closing_row(session, last_day)
            if closing is not None:
                expected = _xnys().previous_session(day.isoformat()).date()
                basis = "closing" if last_day == expected else "approximate"
                lots = self._kept(_lots_from_json(json.loads(closing.payload_json)["lots"]))
                payload = _baseline_to_json(basis, lots, None, last_day)
            else:
                basis = "first_run" if last_day is None else "approximate"
                payload = _baseline_to_json(basis, _first_run_lots(fetched), Decimal("0"), None)
            if basis == "approximate":
                log.warning("No sync since %s: the baseline for %s is approximate", last_day, day)
            session.add(DailyBaseline(day=day, equity=equity, positions_json=payload))

    def _is_stale(self, state: _State, now: datetime) -> bool:
        if not _market_open(now):
            return False
        # Sync age, not trade age: a thinly traded holding can sit quiet for hours and still be
        # right, and syncs reprice it whether or not the stream is up.
        return state.view.realized_failed or now - state.view.synced_at > self._stale_after

    def _load_state(self) -> _State | None:
        with session_scope(self._engine) as session:
            row = session.scalars(
                select(HoldingsSnapshot)
                .where(HoldingsSnapshot.kind == "sync")
                .order_by(HoldingsSnapshot.ts.desc(), HoldingsSnapshot.id.desc())
                .limit(1)
            ).first()
            return _state_from_json(row.payload_json) if row is not None else None
