"""Every headline the app sees is kept for 90 days, so you can search back and, later, test
whether news tags predicted anything. 90 days covers a quarter of earnings and stays small."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, String, Text, delete, or_, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.engine.news import Headline
from mytrader.portfolio.tables import UtcDateTime

KEEP_DAYS = 90


class NewsRow(Base):
    __tablename__ = "news_item"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    symbols: Mapped[str] = mapped_column(String)  # ",AAPL,MSFT," so a symbol is an exact LIKE match
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String)
    url: Mapped[str] = mapped_column(Text)
    catalyst: Mapped[str | None] = mapped_column(String, nullable=True)
    lean: Mapped[str] = mapped_column(String)
    summary: Mapped[str] = mapped_column(Text)


class NewsStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        Base.metadata.create_all(engine, tables=[NewsRow.__table__])

    def save(self, headlines: list[Headline], now: datetime | None = None) -> None:
        if not headlines:
            return
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=KEEP_DAYS)
        with session_scope(self._engine) as s:
            for h in headlines:
                if h.ts < cutoff or s.get(NewsRow, h.id) is not None:
                    continue
                s.add(NewsRow(id=h.id, ts=h.ts, symbols="," + ",".join(h.symbols) + ",", title=h.title,
                              source=h.source, url=h.url, catalyst=h.catalyst, lean=h.lean, summary=h.summary))
            s.execute(delete(NewsRow).where(NewsRow.ts < cutoff))

    def search(self, text: str = "", symbol: str | None = None, days: int = KEEP_DAYS, limit: int = 60) -> list[dict]:
        since = datetime.now(timezone.utc) - timedelta(days=min(days, KEEP_DAYS))
        q = select(NewsRow).where(NewsRow.ts >= since).order_by(NewsRow.ts.desc()).limit(limit)
        if symbol:
            q = q.where(NewsRow.symbols.like(f"%,{symbol.upper()},%"))
        for word in text.split()[:5]:
            like = f"%{word}%"
            q = q.where(or_(NewsRow.title.ilike(like), NewsRow.summary.ilike(like), NewsRow.symbols.ilike(like),
                            NewsRow.catalyst.ilike(like)))
        with session_scope(self._engine) as s:
            return [{"id": r.id, "symbols": [x for x in r.symbols.split(",") if x], "title": r.title,
                     "source": r.source, "url": r.url, "ts": r.ts, "catalyst": r.catalyst, "lean": r.lean,
                     "summary": r.summary} for r in s.scalars(q)]
