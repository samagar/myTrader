"""Portfolio storage. Decimals are stored as text and timestamps as UTC, so neither drifts."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from mytrader.db import Base


class DecimalText(TypeDecorator):
    """Exact Decimal storage; SQLite's NUMERIC would round through a float."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: Decimal | None, dialect) -> str | None:
        return None if value is None else str(value)

    def process_result_value(self, value: str | None, dialect) -> Decimal | None:
        return None if value is None else Decimal(value)


class UtcDateTime(TypeDecorator):
    """Timezone-aware UTC in and out; SQLite's DATETIME alone drops the zone."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("timestamps must be timezone-aware")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=timezone.utc)


class DailyBaseline(Base):
    """Start-of-day equity and the lots held at the prior close, fixed at the day's first sync."""

    __tablename__ = "daily_baseline"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    equity: Mapped[Decimal] = mapped_column(DecimalText)
    positions_json: Mapped[str] = mapped_column(Text)


class HoldingsSnapshot(Base):
    """kind "sync" is the state after a successful sync; "close" is a day's closing lots, and
    "close_pending" is the same while its result waits for realized P&L."""

    __tablename__ = "holdings_snapshot"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    kind: Mapped[str] = mapped_column(String)
    payload_json: Mapped[str] = mapped_column(Text)


class DailyPnl(Base):
    __tablename__ = "daily_pnl"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    pnl: Mapped[Decimal] = mapped_column(DecimalText)
    pct: Mapped[Decimal | None] = mapped_column(DecimalText)  # None when equity_start is zero
    equity_start: Mapped[Decimal] = mapped_column(DecimalText)
    complete: Mapped[bool] = mapped_column(Boolean)  # False: pnl is partial or an estimate
