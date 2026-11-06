"""Signals and their lifecycle. An open signal is waiting for its zone until touched_at is set,
then runs to a stop, a target or a timeout. One that is never touched ends expired and doesn't
count in the record. Results use the worst entry in the zone, so they never flatter."""
import json
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import Engine, or_, select
from sqlalchemy.exc import IntegrityError

from mytrader.backtest.stats import SetupStats, summarize
from mytrader.db import Base, session_scope
from mytrader.engine.indicators import NY
from mytrader.engine.risk import SWING_SESSIONS, RiskPlan
from mytrader.engine.score import Scored
from mytrader.engine.setups import Trigger
from mytrader.engine.tables import SignalRow
from mytrader.models import Bar
from mytrader.portfolio.calendar import next_sessions, session_close


@dataclass(frozen=True)
class Signal:
    id: int
    day: date
    symbol: str
    setup: str
    style: str
    side: str
    entry_low: Decimal
    entry_high: Decimal
    stop: Decimal
    target: Decimal
    reward_risk: Decimal
    shares: int
    risk_usd: Decimal
    valid_until: datetime
    invalidate_price: Decimal
    warnings: list[str]
    reasons: list[str]
    score: int
    checklist: list[dict]
    created_at: datetime
    state: str
    touched_at: datetime | None
    last_price: Decimal | None
    resolved_at: datetime | None
    exit_price: Decimal | None
    r_multiple: Decimal | None
    paper: bool
    action: str | None
    opinion_verdict: str | None
    opinion_text: str | None


SLIPPAGE = Decimal("0.0005")  # per side, the same in backtests and the live record
_JSON = {"warnings": "warnings_json", "reasons": "reasons_json", "checklist": "checklist_json"}


def _to_signal(row: SignalRow) -> Signal:
    values = {}
    for f in fields(Signal):
        values[f.name] = json.loads(getattr(row, _JSON[f.name])) if f.name in _JSON else getattr(row, f.name)
    return Signal(**values)


def _worst_entry(row) -> Decimal:
    return row.entry_high if row.side == "long" else row.entry_low


def _r_multiple(row, price: Decimal) -> Decimal:
    """In multiples of the planned risk, after slippage on the way in and out."""
    sign = 1 if row.side == "long" else -1
    entry = _worst_entry(row)
    fill = entry * (1 + sign * SLIPPAGE)
    exit_price = price * (1 - sign * SLIPPAGE)
    return (exit_price - fill) * sign / abs(entry - row.stop)


def _resolve(row, state: str, price: Decimal | None, ts: datetime) -> None:
    row.state, row.resolved_at, row.exit_price = state, ts, price
    row.r_multiple = None if price is None or row.touched_at is None else _r_multiple(row, price)


def step(row, open_: Decimal, high: Decimal, low: Decimal, last: Decimal, ts: datetime, ended: datetime) -> None:
    """Apply one price range to an open signal: the one lifecycle, live and in backtests.

    `ended` is when the range finished, so a bar from before a signal existed, or from before it
    was entered, never touches it. Stop is checked before target, and a gap through the stop
    exits at the open, where the fill would really be."""
    if ended <= row.created_at or (row.touched_at is not None and ts < row.touched_at):
        return
    long = row.side == "long"
    row.last_price = last
    if row.touched_at is None:
        if ts > row.valid_until:
            _resolve(row, "expired", None, ts)
            return
        if high < row.entry_low or low > row.entry_high:
            past_stop = (low <= row.stop) if long else (high >= row.stop)
            ran_away = (high >= row.invalidate_price) if long else (low <= row.invalidate_price)
            if past_stop or ran_away:
                _resolve(row, "expired", None, ts)
            return
        row.touched_at = ts
    if (low <= row.stop) if long else (high >= row.stop):
        gapped = (open_ < row.stop) if long else (open_ > row.stop)
        _resolve(row, "stop", open_ if gapped else row.stop, ts)
    elif (high >= row.target) if long else (low <= row.target):
        _resolve(row, "target", row.target, ts)


def _timeout_at(row: SignalRow) -> datetime | None:
    day = row.day if row.style == "intraday" else next_sessions(row.day, SWING_SESSIONS)[-1]
    return session_close(day)


class SignalStore:
    def __init__(self, engine: Engine, clock: Callable[[], datetime] | None = None) -> None:
        self._engine = engine
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        Base.metadata.create_all(engine, tables=[SignalRow.__table__])

    def add(self, symbol: str, trigger: Trigger, plan: RiskPlan, scored: Scored, paper: bool) -> Signal | None:
        """None if this symbol and setup already signalled today, so a restart can't duplicate."""
        now = self._clock()
        row = SignalRow(
            day=now.astimezone(NY).date(), symbol=symbol, setup=trigger.setup, style=trigger.style,
            side=trigger.side, entry_low=plan.entry_low, entry_high=plan.entry_high, stop=plan.stop,
            target=plan.target, reward_risk=plan.reward_risk, shares=plan.shares,
            risk_usd=plan.risk_usd, valid_until=plan.valid_until,
            invalidate_price=plan.invalidate_price, warnings_json=json.dumps(plan.warnings),
            reasons_json=json.dumps(trigger.reasons), score=scored.score,
            checklist_json=json.dumps([{"ok": c.ok, "text": c.text} for c in scored.checklist]),
            created_at=now, state="open", paper=paper,
        )
        try:
            with session_scope(self._engine) as session:
                session.add(row)
                session.flush()
                return _to_signal(row)
        except IntegrityError:
            return None

    def get(self, signal_id: int) -> Signal | None:
        with session_scope(self._engine) as session:
            row = session.get(SignalRow, signal_id)
            return None if row is None else _to_signal(row)

    def open(self) -> list[Signal]:
        with session_scope(self._engine) as session:
            rows = session.scalars(select(SignalRow).where(SignalRow.state == "open").order_by(SignalRow.id))
            return [_to_signal(r) for r in rows]

    def today(self) -> list[Signal]:
        """Today's signals, plus older ones still open."""
        day = self._clock().astimezone(NY).date()
        with session_scope(self._engine) as session:
            rows = session.scalars(
                select(SignalRow)
                .where(or_(SignalRow.day == day, SignalRow.state == "open"))
                .order_by(SignalRow.id)
            )
            return [_to_signal(r) for r in rows]

    def taken_today(self) -> list[Signal]:
        """Signals acted on today, oldest result first; unfinished ones come first."""
        day = self._clock().astimezone(NY).date()
        with session_scope(self._engine) as session:
            rows = session.scalars(
                select(SignalRow)
                .where(SignalRow.day == day, SignalRow.action == "taken")
                .order_by(SignalRow.resolved_at.is_not(None), SignalRow.resolved_at, SignalRow.id)
            )
            return [_to_signal(r) for r in rows]

    def set_action(self, signal_id: int, action: str) -> Signal | None:
        """None if the signal is gone or already over."""
        with session_scope(self._engine) as session:
            row = session.get(SignalRow, signal_id)
            if row is None or row.state != "open":
                return None
            row.action = action
            return _to_signal(row)

    def set_opinion(self, signal_id: int, verdict: str, text: str) -> None:
        with session_scope(self._engine) as session:
            row = session.get(SignalRow, signal_id)
            if row is not None:
                row.opinion_verdict, row.opinion_text = verdict, text

    def opinions_today(self) -> int:
        day = self._clock().astimezone(NY).date()
        with session_scope(self._engine) as session:
            return len(list(session.scalars(
                select(SignalRow.id).where(SignalRow.day == day, SignalRow.opinion_verdict.is_not(None))
            )))

    def _apply(self, symbol: str, open_, high, low, last, ts: datetime, ended: datetime) -> list[Signal]:
        with session_scope(self._engine) as session:
            rows = list(session.scalars(
                select(SignalRow).where(SignalRow.state == "open", SignalRow.symbol == symbol)
            ))
            changed = []
            for row in rows:
                before = (row.state, row.touched_at)
                step(row, open_, high, low, last, ts, ended)
                if (row.state, row.touched_at) != before:
                    changed.append(_to_signal(row))
            return changed

    def resolve_tick(self, symbol: str, price: Decimal, ts: datetime) -> list[Signal]:
        return self._apply(symbol, price, price, price, price, ts, ts + timedelta(microseconds=1))

    def resolve_bar(self, bar: Bar) -> list[Signal]:
        return self._apply(bar.symbol, bar.open, bar.high, bar.low, bar.close, bar.ts, bar.ts + timedelta(minutes=1))

    def resolve_daily(self, bar: Bar) -> list[Signal]:
        """A whole day as one range, for days the app wasn't running."""
        return self._apply(bar.symbol, bar.open, bar.high, bar.low, bar.close, bar.ts, bar.ts + timedelta(days=1))

    def expire(self, now: datetime) -> list[Signal]:
        """End untouched signals past valid_until and touched ones past their timeout."""
        with session_scope(self._engine) as session:
            changed = []
            for row in session.scalars(select(SignalRow).where(SignalRow.state == "open")):
                if row.touched_at is None:
                    if now > row.valid_until:
                        _resolve(row, "expired", None, now)
                        changed.append(_to_signal(row))
                    continue
                limit = _timeout_at(row)
                if limit is not None and now >= limit:
                    _resolve(row, "timeout", row.last_price, now)
                    changed.append(_to_signal(row))
            return changed

    def record(
        self,
        style: str | None = None,
        side: str | None = None,
        setup: str | None = None,
        last: int = 30,
        verdict: str | None = None,
        action: str | None = None,
    ) -> SetupStats:
        """Stats over the last resolved signals that were entered."""
        query = select(SignalRow).where(SignalRow.r_multiple.is_not(None))
        filters = ((SignalRow.style, style), (SignalRow.side, side), (SignalRow.setup, setup),
                   (SignalRow.opinion_verdict, verdict), (SignalRow.action, action))
        for column, value in filters:
            if value is not None:
                query = query.where(column == value)
        query = query.order_by(SignalRow.resolved_at.desc(), SignalRow.id.desc()).limit(last)
        with session_scope(self._engine) as session:
            return summarize(list(session.scalars(query)))
