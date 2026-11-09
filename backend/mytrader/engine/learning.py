"""One saved learning per day: the lesson shown that day and a real example from that day's
market, so the Learn tab builds a record of examples over time instead of repeating itself."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import Date, Engine, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.portfolio.calendar import NY

KEEP = 400  # days of learnings returned


class DailyLearning(Base):
    __tablename__ = "daily_learning"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    lesson_id: Mapped[str] = mapped_column(String)
    symbol: Mapped[str | None] = mapped_column(String, nullable=True)
    example: Mapped[str] = mapped_column(Text, default="")


class LearningLog:
    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[DailyLearning.__table__])

    def save_today(self, lesson_id: str, symbol: str | None, example: str) -> dict:
        """Keeps the first example saved today; a day saved without an example takes the first one that comes."""
        day = self._clock().astimezone(NY).date()
        with session_scope(self._engine) as s:
            row = s.get(DailyLearning, day)
            if row is None:
                row = DailyLearning(day=day, lesson_id=lesson_id[:40], symbol=(symbol or None) and symbol[:12],
                                    example=example[:600])
                s.add(row)
            elif not row.example and example:
                row.lesson_id, row.symbol, row.example = lesson_id[:40], (symbol or None) and symbol[:12], example[:600]
            return {"day": row.day, "lesson_id": row.lesson_id, "symbol": row.symbol, "example": row.example}

    def history(self, limit: int = KEEP) -> list[dict]:
        with session_scope(self._engine) as s:
            rows = s.scalars(select(DailyLearning).order_by(DailyLearning.day.desc()).limit(limit)).all()
            return [{"day": r.day, "lesson_id": r.lesson_id, "symbol": r.symbol, "example": r.example} for r in rows]
