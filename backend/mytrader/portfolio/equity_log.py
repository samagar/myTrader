"""Portfolio value through the day. The daily baselines give one point a day; this adds a point every
few minutes while the market is open so the 1-day chart has a shape. Recorded from when it was
introduced: nothing earlier can be rebuilt, because the broker tools in use give only today's value."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import Engine, Integer, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.portfolio.calendar import NY
from mytrader.portfolio.tables import DailyBaseline, DecimalText, UtcDateTime

EVERY = timedelta(minutes=5)
KEEP = timedelta(days=60)


class EquityPoint(Base):
    __tablename__ = "equity_point"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    equity: Mapped[Decimal] = mapped_column(DecimalText)


class EquityLog:
    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[EquityPoint.__table__])

    def record(self, equity: Decimal) -> bool:
        """Store a point unless one was stored in the last five minutes. True if stored."""
        now = self._clock()
        with session_scope(self._engine) as s:
            last = s.scalars(select(EquityPoint).order_by(EquityPoint.ts.desc()).limit(1)).first()
            if last is not None and now - last.ts < EVERY:
                return False
            s.add(EquityPoint(ts=now.astimezone(timezone.utc), equity=equity))
            for old in s.scalars(select(EquityPoint).where(EquityPoint.ts < now - KEEP)):
                s.delete(old)
        return True

    def series(self, start: datetime | None, end_equity: Decimal | None = None) -> list[tuple[datetime, Decimal]]:
        """(time, value) from `start`: each day's opening value, the intraday points, then now."""
        now = self._clock()
        out: list[tuple[datetime, Decimal]] = []
        with session_scope(self._engine) as s:
            for b in s.scalars(select(DailyBaseline).order_by(DailyBaseline.day)):
                out.append((_open(b.day), b.equity))
            for p in s.scalars(select(EquityPoint).order_by(EquityPoint.ts)):
                out.append((p.ts, p.equity))
        if end_equity is not None:
            out.append((now, end_equity))
        out.sort(key=lambda x: x[0])
        return [(t, v) for t, v in out if start is None or t >= start]


def _open(day: date) -> datetime:
    return datetime.combine(day, time(9, 30), tzinfo=NY).astimezone(timezone.utc)
