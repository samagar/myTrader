"""Accounts sorted into Regular and Day trading, with each account's equity, today's change and
realized gains by day. Equity change includes deposits and withdrawals, so it is a close
estimate of the day's P&L, not an exact one."""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal, NamedTuple

from sqlalchemy import Boolean, Date, Engine, String, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.models import AccountSnapshot
from mytrader.portfolio.calendar import NY
from mytrader.portfolio.tables import DecimalText

log = logging.getLogger(__name__)
Kind = Literal["regular", "day"]


class AccountKind(Base):
    __tablename__ = "account_kind"

    account_id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String)


class AccountSeen(Base):
    """When an account first showed up, and whether you have classified it since."""

    __tablename__ = "account_seen"

    account_id: Mapped[str] = mapped_column(String, primary_key=True)
    first_seen: Mapped[date] = mapped_column(Date)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class AccountName(Base):
    """A name you give an account. Robinhood sends only the number."""

    __tablename__ = "account_name"

    account_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)


class AccountDay(Base):
    """One account on one day: equity at the last sync, and realized P&L when it was read."""

    __tablename__ = "account_day"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    account_id: Mapped[str] = mapped_column(String, primary_key=True)
    equity: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    realized: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)


class _Row(NamedTuple):
    day: date
    account_id: str
    equity: Decimal | None
    realized: Decimal | None


def mask(account: str) -> str:
    return f"••••{account[-4:]}"


def _pct(amount: Decimal | None, base: Decimal | None) -> Decimal | None:
    if amount is None or not base:
        return None
    return (amount / base * 100).quantize(Decimal("0.01"))


class AccountBook:
    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[AccountKind.__table__, AccountDay.__table__, AccountSeen.__table__, AccountName.__table__])
        self._backfilled = False

    # --- classification -----------------------------------------------------------------

    def kinds(self) -> dict[str, str]:
        with session_scope(self._engine) as s:
            return {r.account_id: r.kind for r in s.scalars(select(AccountKind))}

    def set_kind(self, masked: str, kind: str) -> None:
        """Set by the masked id the UI shows; unknown ids are an error."""
        if kind not in ("regular", "day"):
            raise ValueError("Pick Regular or Day trading.")
        with session_scope(self._engine) as s:
            known = set(s.scalars(select(AccountDay.account_id).distinct())) | set(s.scalars(select(AccountKind.account_id)))
            matches = [a for a in known if mask(a) == masked]
            if not matches:
                raise ValueError("No such account.")
            for a in matches:
                row = s.get(AccountKind, a)
                if row is None:
                    s.add(AccountKind(account_id=a, kind=kind))
                else:
                    row.kind = kind
                seen = s.get(AccountSeen, a)
                if seen is not None:
                    seen.confirmed = True

    def set_name(self, masked: str, name: str) -> None:
        """Name an account by the masked id the UI shows; an empty name clears it."""
        name = name.strip()[:30]
        with session_scope(self._engine) as s:
            known = set(s.scalars(select(AccountDay.account_id).distinct())) | set(s.scalars(select(AccountKind.account_id)))
            matches = [a for a in known if mask(a) == masked]
            if not matches:
                raise ValueError("No such account.")
            for a in matches:
                row = s.get(AccountName, a)
                if not name:
                    if row is not None:
                        s.delete(row)
                elif row is None:
                    s.add(AccountName(account_id=a, name=name))
                else:
                    row.name = name

    # --- recording ----------------------------------------------------------------------

    def _today(self) -> date:
        return self._clock().astimezone(NY).date()

    def record(self, accounts: list[AccountSnapshot], realized: dict[str, Decimal] | None) -> None:
        day = self._today()
        with session_scope(self._engine) as s:
            for a in accounts:
                row = s.get(AccountDay, (day, a.account_id))
                if row is None:
                    row = AccountDay(day=day, account_id=a.account_id)
                    s.add(row)
                row.equity = a.equity
                if realized is not None and a.account_id in realized:
                    row.realized = realized[a.account_id]
                if s.get(AccountKind, a.account_id) is None:
                    s.add(AccountKind(account_id=a.account_id, kind="regular"))
                    s.add(AccountSeen(account_id=a.account_id, first_seen=day, confirmed=False))

    async def backfill(self, account_ids: list[str], fetch: Callable[[date], Awaitable[dict[str, Decimal]]]) -> None:
        """Fill realized P&L for this month's earlier trading days, once."""
        if self._backfilled:
            return
        self._backfilled = True
        today = self._today()
        day = today.replace(day=1)
        while day < today:
            if day.weekday() < 5:
                with session_scope(self._engine) as s:
                    have = s.get(AccountDay, (day, account_ids[0])) if account_ids else None
                    if have is not None and have.realized is not None:
                        day += timedelta(days=1)
                        continue
                try:
                    got = await fetch(day)
                except Exception as exc:  # noqa: BLE001 - a missing month is not worth failing a sync
                    log.warning("Realized backfill stopped at %s: %s", day, type(exc).__name__)
                    return
                with session_scope(self._engine) as s:
                    for acct, value in got.items():
                        row = s.get(AccountDay, (day, acct))
                        if row is None:
                            s.add(AccountDay(day=day, account_id=acct, realized=value))
                        else:
                            row.realized = value
            day += timedelta(days=1)

    # --- views --------------------------------------------------------------------------

    def calendar(self, masked: list[str], month: date | None = None) -> dict:
        """The day-by-day realized gain for the accounts you pick (by the masked ids the UI shows)."""
        first = (month or self._today()).replace(day=1)
        with session_scope(self._engine) as s:
            rows = [_Row(r.day, r.account_id, r.equity, r.realized) for r in s.scalars(select(AccountDay).order_by(AccountDay.day))]
        wanted = set(masked)
        ids = {r.account_id for r in rows if mask(r.account_id) in wanted}
        calendar, month_sum, start_equity = _calendar(rows, ids, first)
        return {"month": first.isoformat(), "calendar": calendar, "month_gain": month_sum,
                "month_gain_pct": _pct(month_sum, start_equity), "month_equity_base": start_equity}

    def view(self, month: date | None = None) -> dict:
        today = self._today()
        first = (month or today).replace(day=1)
        kinds = self.kinds()
        with session_scope(self._engine) as s:
            names = {r.account_id: r.name for r in s.scalars(select(AccountName))}
            fresh = {r.account_id: r.first_seen for r in s.scalars(select(AccountSeen)) if not r.confirmed}
            rows = [_Row(r.day, r.account_id, r.equity, r.realized)
                    for r in s.scalars(select(AccountDay).order_by(AccountDay.day))]
        by_acct: dict[str, list[AccountDay]] = {}
        for r in rows:
            by_acct.setdefault(r.account_id, []).append(r)
        accounts = []
        for acct, days in sorted(by_acct.items()):
            latest = next((d for d in reversed(days) if d.equity is not None), None)
            if latest is None or latest.day < today - timedelta(days=7):
                continue  # an account that has stopped reporting
            prior = next((d for d in reversed(days) if d.day < latest.day and d.equity is not None), None)
            change = latest.equity - prior.equity if prior else None
            realized = latest.realized if latest.day == today else None
            accounts.append({
                "id": mask(acct), "kind": kinds.get(acct, "regular"), "equity": latest.equity,
                "name": names.get(acct), "is_new": acct in fresh, "first_seen": fresh.get(acct),
                "day_change": change, "day_pct": _pct(change, prior.equity if prior else None),
                "realized": realized,
                "unrealized": (change - realized) if change is not None and realized is not None else None,
            })

        def group(kind: str | None) -> dict:
            mine = [a for a in accounts if kind is None or a["kind"] == kind]
            eq = sum((a["equity"] for a in mine), Decimal("0"))
            known = [a for a in mine if a["day_change"] is not None]
            change = sum((a["day_change"] for a in known), Decimal("0")) if known else None
            base = sum((a["equity"] - a["day_change"] for a in known), Decimal("0")) if known else None
            rl = [a["realized"] for a in mine if a["realized"] is not None]
            realized = sum(rl, Decimal("0")) if rl else None
            return {"count": len(mine), "equity": eq if mine else None, "day_change": change,
                    "day_pct": _pct(change, base), "realized": realized,
                    "unrealized": (change - realized) if change is not None and realized is not None else None}

        day_ids = {a for a, k in kinds.items() if k == "day"}
        calendar, month_sum, start_equity = _calendar(rows, day_ids, first)
        calendar = [{k: v for k, v in c.items() if k != "base"} for c in calendar]
        if start_equity is None:  # backfilled days carry no equity; use today's as the base
            start_equity = group("day")["equity"]
        return {
            "month": first.isoformat(),
            "accounts": accounts,
            "all": group(None), "day": group("day"), "regular": group("regular"),
            "calendar": calendar,
            "month_gain": month_sum, "month_gain_pct": _pct(month_sum, start_equity),
            "month_equity_base": start_equity,
        }


def _calendar(rows: list, ids: set[str], first: date) -> tuple[list[dict], Decimal | None, Decimal | None]:
    """Realized gain by day for some accounts in one month: each day's amount, its percent of the
    equity then, and the equity base, so another source (practice trades) can be folded in."""
    calendar: list[dict] = []
    month_sum: Decimal | None = None
    start_equity: Decimal | None = None
    for d in sorted({r.day for r in rows if r.account_id in ids and first <= r.day < _next_month(first)}):
        todays = [r for r in rows if r.day == d and r.account_id in ids]
        rl = [r.realized for r in todays if r.realized is not None]
        amount = sum(rl, Decimal("0")) if rl else None
        eq = [r.equity for r in todays if r.equity is not None]
        base = sum(eq, Decimal("0")) if eq else None
        if base is not None and start_equity is None:
            start_equity = base
        calendar.append({"day": d.isoformat(), "pnl": amount, "pct": _pct(amount, base), "base": base})
        if amount is not None:
            month_sum = (month_sum or Decimal("0")) + amount
    return calendar, month_sum, start_equity


def _next_month(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)
