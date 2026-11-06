"""The tradable universe: Alpaca's active, tradable US equities filtered by price and liquidity.

The spec's Robinhood-tradable check would need another tool, so Alpaca's list stands in and the
signal card says to confirm in Robinhood.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Boolean, Engine, String, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.config import Settings
from mytrader.db import Base, session_scope
from mytrader.models import Bar
from mytrader.portfolio.tables import DecimalText
from mytrader.providers.alpaca_assets import Asset

MIN_PRICE = Decimal("5")  # spec: price > $5
MIN_AVG_DOLLAR_VOLUME = Decimal("20000000")  # spec: average dollar volume >= $20M
HISTORY_SESSIONS = 20
MAX_BAR_AGE = timedelta(days=7)
UNIVERSE_DAYS = 45


@dataclass(frozen=True)
class UniverseMember:
    symbol: str
    avg_dollar_volume: Decimal
    shortable: bool
    easy_to_borrow: bool


def build_universe(
    assets: list[Asset],
    daily_bars: dict[str, list[Bar]],
    settings: Settings,
    as_of: datetime | None = None,
) -> list[UniverseMember]:
    """Members need 20 completed daily bars, latest close > $5, and mean close x volume over the
    last 20 sessions >= $20M. Callers pass completed sessions only. `settings` is reserved for
    configurable thresholds; the spec defaults apply today."""
    members = []
    for a in assets:
        bars = sorted(daily_bars.get(a.symbol, []), key=lambda b: b.ts)
        if len(bars) < HISTORY_SESSIONS:
            continue
        if as_of is not None and as_of - bars[-1].ts > MAX_BAR_AGE:
            continue  # stopped trading: delisted or halted
        last = bars[-HISTORY_SESSIONS:]
        if bars[-1].close <= MIN_PRICE:
            continue
        avg = sum((b.close * b.volume for b in last), Decimal(0)) / HISTORY_SESSIONS
        if avg < MIN_AVG_DOLLAR_VOLUME:
            continue
        members.append(UniverseMember(a.symbol, avg, a.shortable, a.easy_to_borrow))
    return members


async def refresh_universe(universe: "Universe", assets, cache, settings: Settings, now: datetime) -> list[UniverseMember]:
    """Rebuild from Alpaca's list and completed sessions, a batch of symbols at a time."""
    listed = await assets.list_tradable()
    end = now - timedelta(days=1)
    bars = await cache.get([a.symbol for a in listed], "1Day", now - timedelta(days=UNIVERSE_DAYS), end)
    members = build_universe(listed, bars, settings, as_of=now)
    universe.save(members)
    return members


class UniverseRow(Base):
    __tablename__ = "universe"

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    avg_dollar_volume: Mapped[Decimal] = mapped_column(DecimalText)
    shortable: Mapped[bool] = mapped_column(Boolean)
    easy_to_borrow: Mapped[bool] = mapped_column(Boolean)


class Universe:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        Base.metadata.create_all(engine, tables=[UniverseRow.__table__])

    def load(self) -> list[UniverseMember]:
        with session_scope(self._engine) as s:
            rows = s.scalars(select(UniverseRow).order_by(UniverseRow.symbol)).all()
            return [
                UniverseMember(r.symbol, r.avg_dollar_volume, r.shortable, r.easy_to_borrow)
                for r in rows
            ]

    def save(self, members: list[UniverseMember]) -> None:
        """Replace the stored universe, all at once or not at all."""
        with session_scope(self._engine) as s:
            s.execute(delete(UniverseRow))
            s.add_all(
                UniverseRow(
                    symbol=m.symbol, avg_dollar_volume=m.avg_dollar_volume,
                    shortable=m.shortable, easy_to_borrow=m.easy_to_borrow,
                )
                for m in members
            )
