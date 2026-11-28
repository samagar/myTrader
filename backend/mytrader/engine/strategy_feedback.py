"""What was learned while a strategy was running. Each item belongs to the strategy that ran on the day it
came from, and Autopilot reads a strategy's feedback when it plans a day under that strategy."""
from __future__ import annotations

from datetime import datetime, timezone
from collections.abc import Callable

from sqlalchemy import DateTime, Engine, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope

TEXT_MAX = 400
KINDS = ("went_wrong", "why", "learning", "suggestion", "lesson")


class StrategyFeedback(Base):
    __tablename__ = "strategy_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day: Mapped[str] = mapped_column(String(10))
    strategy: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(12), default="postmortem")


def _row(r: StrategyFeedback) -> dict:
    made = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=timezone.utc)
    return {"id": f"f:{r.id}", "created_at": made, "day": r.day, "strategy": r.strategy, "kind": r.kind, "text": r.text,
            "source": r.source, "general": False}


class FeedbackBook:
    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[StrategyFeedback.__table__])

    def add(self, strategy: str, day: str, kind: str, text: str, source: str = "postmortem") -> bool:
        """Adds one item unless the same one is already there. Returns whether it was new."""
        text = " ".join(str(text).split())[:TEXT_MAX]
        if not text or kind not in KINDS:
            return False
        with session_scope(self._engine) as s:
            dup = s.scalars(select(StrategyFeedback).where(
                StrategyFeedback.strategy == strategy, StrategyFeedback.day == day,
                StrategyFeedback.kind == kind, StrategyFeedback.text == text)).first()
            if dup is not None:
                return False
            s.add(StrategyFeedback(created_at=self._clock().astimezone(timezone.utc), day=day, strategy=strategy,
                                   kind=kind, text=text, source=source[:12]))
            return True

    def for_strategy(self, strategy: str, limit: int = 60) -> list[dict]:
        with session_scope(self._engine) as s:
            rows = s.scalars(select(StrategyFeedback).where(StrategyFeedback.strategy == strategy)
                             .order_by(StrategyFeedback.day.desc(), StrategyFeedback.id.desc()).limit(limit)).all()
            return [_row(r) for r in rows]

    def texts(self, strategy: str, limit: int = 8) -> list[str]:
        """What Autopilot reads when it plans a day under this strategy."""
        return [f"{r['day']}: {r['text']}" for r in self.for_strategy(strategy, limit)]

    def delete(self, feedback_id: int) -> bool:
        with session_scope(self._engine) as s:
            row = s.get(StrategyFeedback, feedback_id)
            if row is None:
                return False
            s.delete(row)
            return True


def attach_review(book: FeedbackBook, strategy: str, day: str, advice: dict) -> int:
    """File a post-mortem's findings under the strategy that ran that day. Returns how many were new."""
    n = 0
    for kind, items in (("went_wrong", advice.get("went_wrong") or []), ("why", advice.get("why") or []), ("learning", advice.get("learnings") or [])):
        for t in items:
            n += book.add(strategy, day, kind, t)
    for s in advice.get("suggestions") or []:
        n += book.add(strategy, day, "suggestion", f"{s.get('change', '')} ({s.get('goal', 'losses')}, {s.get('confidence', 'low')} confidence)")
    return n
