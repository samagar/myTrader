"""Stocks the user follows. Always in the morning list and the scan."""
import re

from sqlalchemy import Engine, String, delete, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope

SYMBOL = re.compile(r"^[A-Z]{1,5}([.\-][A-Z])?$")


class WatchRow(Base):
    __tablename__ = "watchlist"

    symbol: Mapped[str] = mapped_column(String, primary_key=True)


class Watchlist:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        Base.metadata.create_all(engine, tables=[WatchRow.__table__])

    def symbols(self) -> list[str]:
        with session_scope(self._engine) as s:
            return list(s.scalars(select(WatchRow.symbol).order_by(WatchRow.symbol)))

    def add(self, symbol: str) -> str:
        """The cleaned symbol; ValueError when it is not a plausible ticker."""
        clean = symbol.strip().upper()
        if not SYMBOL.match(clean):
            raise ValueError("Enter a ticker such as AAPL.")
        with session_scope(self._engine) as s:
            if s.get(WatchRow, clean) is None:
                s.add(WatchRow(symbol=clean))
        return clean

    def remove(self, symbol: str) -> None:
        with session_scope(self._engine) as s:
            s.execute(delete(WatchRow).where(WatchRow.symbol == symbol.strip().upper()))
