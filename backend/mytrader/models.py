"""Domain models. Money/quantities are Decimal; timestamps are tz-aware UTC.

Short positions carry a negative qty.
"""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class AccountSnapshot:
    account_id: str
    equity: Decimal
    buying_power: Decimal
    as_of: datetime


@dataclass(frozen=True)
class Position:
    account_id: str
    symbol: str
    qty: Decimal  # negative for short positions
    avg_cost: Decimal
    broker_price: Decimal | None


@dataclass(frozen=True)
class ClosedTrade:
    """One closing fill with the gain it realized, as Robinhood's trade history reports it."""
    account_id: str
    symbol: str
    side: str  # "sell" closes a long, "buy" covers a short
    qty: Decimal
    price: Decimal
    realized: Decimal
    ts: datetime


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: Decimal
    prior_close: Decimal
    ts: datetime


@dataclass(frozen=True)
class Bar:
    symbol: str
    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
