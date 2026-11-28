"""The practice account: a pretend balance traded against real prices.

You pick an idea from the Morning list or Trade now and the app "fills" it at the live price,
then follows it to its stop, target or time limit using real minute bars. No order ever leaves
the app and no broker account is touched. Sizing follows the same rule as real signals: risk a
fixed share of the account on each trade, never more cash than the account holds."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import ROUND_FLOOR, Decimal

from sqlalchemy import Engine, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.models import Bar
from mytrader.portfolio.calendar import NY, next_sessions, session_close
from mytrader.portfolio.tables import DecimalText, UtcDateTime

START_BALANCE = Decimal("20000")
SWING_SESSIONS = 5
MINUTE = timedelta(minutes=1)
CENT = Decimal("0.01")


class _AccountCols:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    start_balance: Mapped[Decimal] = mapped_column(DecimalText)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime)


class PaperAccount(_AccountCols, Base):
    __tablename__ = "paper_account"


class AutoAccount(_AccountCols, Base):
    """The autopilot's own pretend account, kept apart from the one you trade by hand."""
    __tablename__ = "autopilot_account"


class _TradeCols:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String)
    side: Mapped[str] = mapped_column(String)  # long | short
    style: Mapped[str] = mapped_column(String)  # day | swing
    source: Mapped[str] = mapped_column(String)  # morning | trade_now | search
    setup: Mapped[str | None] = mapped_column(String, nullable=True)
    qty: Mapped[int] = mapped_column(Integer)
    entry: Mapped[Decimal] = mapped_column(DecimalText)
    stop: Mapped[Decimal] = mapped_column(DecimalText)
    target: Mapped[Decimal] = mapped_column(DecimalText)
    risk_usd: Mapped[Decimal] = mapped_column(DecimalText)
    opened_at: Mapped[datetime] = mapped_column(UtcDateTime)
    state: Mapped[str] = mapped_column(String, default="open")  # open | target | stop | timeout | manual
    exit_price: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    pnl: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    r_multiple: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)


class PaperTrade(_TradeCols, Base):
    __tablename__ = "paper_trade"


class AutoTrade(_TradeCols, Base):
    __tablename__ = "autopilot_trade"


def _pnl(side: str, qty: int, entry: Decimal, exit_price: Decimal) -> Decimal:
    return (exit_price - entry) * qty * (1 if side == "long" else -1)


def _row(t: _TradeCols, price: Decimal | None) -> dict:
    live = None
    if t.state == "open" and price is not None:
        live = _pnl(t.side, t.qty, t.entry, price)
    return {
        "id": t.id, "symbol": t.symbol, "side": t.side, "style": t.style, "source": t.source, "setup": t.setup,
        "qty": t.qty, "entry": t.entry, "stop": t.stop, "target": t.target, "risk_usd": t.risk_usd,
        "opened_at": t.opened_at, "state": t.state, "exit_price": t.exit_price, "closed_at": t.closed_at,
        "pnl": t.pnl if t.state != "open" else live, "r_multiple": t.r_multiple, "price": price,
    }


class PaperBook:
    def __init__(self, engine: Engine, clock: Callable[[], datetime], risk_pct: Callable[[], Decimal],
                 account: type[_AccountCols] = PaperAccount, trade: type[_TradeCols] = PaperTrade) -> None:
        self._engine, self._clock, self._risk_pct = engine, clock, risk_pct
        self._A, self._T = account, trade
        Base.metadata.create_all(engine, tables=[account.__table__, trade.__table__])

    # --- account ------------------------------------------------------------------------

    def _start(self, s) -> Decimal:
        acct = s.get(self._A, 1)
        if acct is None:
            acct = self._A(id=1, start_balance=START_BALANCE, started_at=self._clock())
            s.add(acct)
        return acct.start_balance

    def reset(self, balance: Decimal = START_BALANCE) -> None:
        """Wipe the practice account and start again with `balance`."""
        if not (Decimal("1000") <= balance <= Decimal("10000000")):
            raise ValueError("Pick a balance between $1,000 and $10,000,000.")
        with session_scope(self._engine) as s:
            for t in s.scalars(select(self._T)):
                s.delete(t)
            acct = s.get(self._A, 1)
            if acct is None:
                s.add(self._A(id=1, start_balance=balance, started_at=self._clock()))
            else:
                acct.start_balance, acct.started_at = balance, self._clock()

    def set_base(self, balance: Decimal) -> None:
        """Change the account's base value without touching any trade. Cash and equity move by the difference."""
        if not (Decimal("1000") <= balance <= Decimal("10000000")):
            raise ValueError("Pick a balance between $1,000 and $10,000,000.")
        with session_scope(self._engine) as s:
            self._start(s)
            s.get(self._A, 1).start_balance = balance

    def base(self) -> Decimal:
        with session_scope(self._engine) as s:
            return self._start(s)

    def open_symbols(self) -> list[tuple[str, datetime]]:
        with session_scope(self._engine) as s:
            return [(t.symbol, t.opened_at) for t in s.scalars(select(self._T).where(self._T.state == "open"))]

    # --- trading ------------------------------------------------------------------------

    def open_trade(self, symbol: str, side: str, style: str, price: Decimal, stop: Decimal, target: Decimal,
                   source: str, setup: str | None = None, again: bool = False,
                   max_notional: Decimal | None = None, qty: int | None = None) -> dict:
        """Fill at `price`. Refuses a plan whose stop or target sits on the wrong side of it, and a
        second open trade in the same stock unless `again` says it is meant (a separate lot)."""
        if side not in ("long", "short") or style not in ("day", "swing"):
            raise ValueError("Unknown trade type.")
        sign = 1 if side == "long" else -1
        if not ((price - stop) * sign > 0 and (target - price) * sign > 0):
            raise ValueError(
                f"The price (${price:.2f}) is already past the plan's stop (${stop:.2f}) or target "
                f"(${target:.2f}). Skip this one.")
        with session_scope(self._engine) as s:
            start = self._start(s)
            trades = list(s.scalars(select(self._T)))
            if not again and any(t.state == "open" and t.symbol == symbol for t in trades):
                raise ValueError(f"You already have an open practice trade in {symbol}.")
            realized = sum((t.pnl or Decimal(0) for t in trades if t.state != "open"), Decimal(0))
            invested = sum((t.entry * t.qty for t in trades if t.state == "open"), Decimal(0))
            power = start + realized - invested
            risk_each = abs(price - stop)
            budget = (start + realized) * self._risk_pct() / 100
            if qty is not None:  # the owner chose the size, so refuse rather than shrink it
                if qty * price > power:
                    raise ValueError(f"{qty} shares cost ${qty * price:,.2f}, and only ${power:,.2f} of practice cash is free.")
            else:
                qty = int((budget / risk_each).to_integral_value(ROUND_FLOOR))
                qty = min(qty, int((power / price).to_integral_value(ROUND_FLOOR)))
                if max_notional is not None:
                    qty = min(qty, int((max_notional / price).to_integral_value(ROUND_FLOOR)))
            if qty < 1:
                raise ValueError("Not enough practice cash for even one share of that.")
            trade = self._T(
                symbol=symbol, side=side, style=style, source=source, setup=setup, qty=qty, entry=price,
                stop=stop, target=target, risk_usd=(risk_each * qty).quantize(CENT), opened_at=self._clock())
            s.add(trade)
            s.flush()
            return _row(trade, price)

    def close_trade(self, trade_id: int, price: Decimal, state: str = "manual", at: datetime | None = None) -> None:
        with session_scope(self._engine) as s:
            t = s.get(self._T, trade_id)
            if t is None or t.state != "open":
                raise ValueError("No such open practice trade.")
            self._finish(t, price, state, at or self._clock())

    @staticmethod
    def _finish(t: _TradeCols, price: Decimal, state: str, at: datetime) -> None:
        t.state, t.exit_price, t.closed_at = state, price, at
        t.pnl = _pnl(t.side, t.qty, t.entry, price).quantize(CENT)
        t.r_multiple = (t.pnl / t.risk_usd).quantize(Decimal("0.01")) if t.risk_usd else Decimal(0)

    # --- following the trades -----------------------------------------------------------

    def resolve(self, bars: dict[str, list[Bar]]) -> int:
        """Walk real minute bars after each fill. If one bar touches both stop and target the stop
        counts, the cautious reading. Returns how many trades ended."""
        now, ended = self._clock(), 0
        with session_scope(self._engine) as s:
            for t in s.scalars(select(self._T).where(self._T.state == "open")):
                opened_day = t.opened_at.astimezone(NY).date()
                last_day = opened_day if t.style == "day" else next_sessions(opened_day, SWING_SESSIONS)[-1]
                after = t.opened_at.replace(second=0, microsecond=0)
                mine = sorted((b for b in bars.get(t.symbol, [])
                               if b.ts > after and b.ts.astimezone(NY).date() <= last_day), key=lambda b: b.ts)
                long = t.side == "long"
                done = False
                for b in mine:
                    hit_stop = b.low <= t.stop if long else b.high >= t.stop
                    hit_target = b.high >= t.target if long else b.low <= t.target
                    if hit_stop:
                        gap = min(b.open, t.stop) if long else max(b.open, t.stop)
                        self._finish(t, gap, "stop", b.ts + MINUTE)
                    elif hit_target:
                        self._finish(t, t.target, "target", b.ts + MINUTE)
                    else:
                        continue
                    done = True
                    break
                if not done:
                    close = session_close(last_day)
                    if close is not None and now >= close and mine:
                        self._finish(t, mine[-1].close, "timeout", close)
                        done = True
                ended += int(done)
        return ended

    # --- the picture --------------------------------------------------------------------

    def view(self, prices: dict[str, Decimal]) -> dict:
        with session_scope(self._engine) as s:
            start = self._start(s)
            trades = list(s.scalars(select(self._T).order_by(self._T.id.desc())))
            rows = [_row(t, prices.get(t.symbol)) for t in trades]
        closed = [r for r in rows if r["state"] != "open"]
        open_ = [r for r in rows if r["state"] == "open"]
        realized = sum((r["pnl"] for r in closed), Decimal(0))
        unrealized = sum((r["pnl"] for r in open_ if r["pnl"] is not None), Decimal(0))
        invested = sum((r["entry"] * r["qty"] for r in open_), Decimal(0))
        wins = [r for r in closed if r["pnl"] > 0]
        rs = [r["r_multiple"] for r in closed if r["r_multiple"] is not None]
        return {
            "start_balance": start, "equity": start + realized + unrealized, "cash": start + realized - invested,
            "realized": realized, "unrealized": unrealized, "open": open_, "closed": closed[:100],
            "stats": {
                "trades": len(closed),
                "win_rate": (Decimal(len(wins)) / len(closed)) if closed else None,
                "expectancy_r": (sum(rs, Decimal(0)) / len(rs)) if rs else None,
            },
            "as_of": datetime.now(timezone.utc),
        }
