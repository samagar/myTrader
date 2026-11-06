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


class SetupStatsRow(Base):
    __tablename__ = "setup_stats"

    setup: Mapped[str] = mapped_column(String, primary_key=True)
    trades: Mapped[int] = mapped_column(Integer)
    win_rate: Mapped[Decimal] = mapped_column(DecimalText)
    avg_win_r: Mapped[Decimal] = mapped_column(DecimalText)
    avg_loss_r: Mapped[Decimal] = mapped_column(DecimalText)
    expectancy_r: Mapped[Decimal] = mapped_column(DecimalText)
    max_drawdown_r: Mapped[Decimal] = mapped_column(DecimalText)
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
                          row.expectancy_r, row.max_drawdown_r)


def is_live_allowed(engine: Engine, setup: str) -> bool:
    """Off until proven: no stats row, too few trades or no edge all mean no live signals."""
    stats = load_stats(engine, setup)
    return stats is not None and stats.trades >= MIN_TRADES and stats.expectancy_r > 0
