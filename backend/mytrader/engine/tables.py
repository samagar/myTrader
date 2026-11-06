"""Signal storage. Decimals as text and timestamps as UTC, like the portfolio tables."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base
from mytrader.portfolio.tables import DecimalText, UtcDateTime


class SignalRow(Base):
    __tablename__ = "signals"
    __table_args__ = (UniqueConstraint("symbol", "setup", "day"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)  # New York date it was created
    symbol: Mapped[str] = mapped_column(String)
    setup: Mapped[str] = mapped_column(String)
    style: Mapped[str] = mapped_column(String)
    side: Mapped[str] = mapped_column(String)
    entry_low: Mapped[Decimal] = mapped_column(DecimalText)
    entry_high: Mapped[Decimal] = mapped_column(DecimalText)
    stop: Mapped[Decimal] = mapped_column(DecimalText)
    target: Mapped[Decimal] = mapped_column(DecimalText)
    reward_risk: Mapped[Decimal] = mapped_column(DecimalText)
    shares: Mapped[int] = mapped_column(Integer)
    risk_usd: Mapped[Decimal] = mapped_column(DecimalText)
    valid_until: Mapped[datetime] = mapped_column(UtcDateTime)
    invalidate_price: Mapped[Decimal] = mapped_column(DecimalText)
    warnings_json: Mapped[str] = mapped_column(Text)
    reasons_json: Mapped[str] = mapped_column(Text)
    score: Mapped[int] = mapped_column(Integer)
    checklist_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime)
    state: Mapped[str] = mapped_column(String, index=True)  # open|expired|target|stop|timeout
    touched_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    last_price: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    exit_price: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    r_multiple: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    paper: Mapped[bool] = mapped_column(Boolean)
    action: Mapped[str | None] = mapped_column(String, nullable=True)  # taken|skipped
    opinion_verdict: Mapped[str | None] = mapped_column(String, nullable=True)
    opinion_text: Mapped[str | None] = mapped_column(Text, nullable=True)
