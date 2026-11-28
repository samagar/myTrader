"""Backtest results per setup, and the gate that decides whether a setup may go live."""
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Engine, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.backtest.stats import SetupStats
from mytrader.db import Base, session_scope
from mytrader.portfolio.tables import DecimalText, UtcDateTime

MIN_TRADES = 100
MIN_EXPECTANCY = Decimal("0.05")  # a margin: tests on today's survivors run a little optimistic
# Rules that haven't proven an edge but may run in Practice mode only, to build a live record.
# See docs/backtests/2026-11-07-live-filters.md. setup -> (minimum opening gap %, minimum score)
PRACTICE_RULES = {"orb_long": (Decimal("3"), 80)}


class SetupStatsRow(Base):
    __tablename__ = "setup_stats"

    setup: Mapped[str] = mapped_column(String, primary_key=True)
    trades: Mapped[int] = mapped_column(Integer)
    win_rate: Mapped[Decimal] = mapped_column(DecimalText)
    avg_win_r: Mapped[Decimal] = mapped_column(DecimalText)
    avg_loss_r: Mapped[Decimal] = mapped_column(DecimalText)
    expectancy_r: Mapped[Decimal] = mapped_column(DecimalText)
    max_drawdown_r: Mapped[Decimal] = mapped_column(DecimalText)
    worst_half_r: Mapped[Decimal] = mapped_column(DecimalText)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime)


def save_stats(engine: Engine, setup: str, stats: SetupStats) -> None:
    with session_scope(engine) as session:
        session.merge(SetupStatsRow(setup=setup, updated_at=datetime.now(timezone.utc), **asdict(stats)))


def load_stats(engine: Engine, setup: str) -> SetupStats | None:
    with session_scope(engine) as session:
        row = session.get(SetupStatsRow, setup)
        if row is None:
            return None
        return SetupStats(row.trades, row.win_rate, row.avg_win_r, row.avg_loss_r,
                          row.expectancy_r, row.max_drawdown_r, row.worst_half_r)


def is_live_allowed(engine: Engine, setup: str) -> bool:
    """Off until proven: enough trades, a real margin, and an edge in both halves of the test."""
    stats = load_stats(engine, setup)
    return (
        stats is not None and stats.trades >= MIN_TRADES
        and stats.expectancy_r >= MIN_EXPECTANCY and stats.worst_half_r > 0
    )
