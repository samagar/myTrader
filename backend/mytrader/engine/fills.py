"""Matches your real fills to signals, so the record can show what you did, not just the engine."""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True)
class Fill:
    account_id: str
    symbol: str
    side: Literal["buy", "sell"]
    qty: Decimal
    price: Decimal
    ts: datetime


@dataclass(frozen=True)
class Match:
    signal_id: int
    fills: list[Fill]
    qty: Decimal
    avg_price: Decimal
    slippage_pct: Decimal  # positive means a worse price than the worst entry in the zone


def _belongs(signal, fill: Fill) -> bool:
    entry_side = "buy" if signal.side == "long" else "sell"
    end = signal.resolved_at
    return (
        fill.symbol == signal.symbol and fill.side == entry_side and fill.ts >= signal.created_at
        and (end is None or fill.ts <= end)
    )


def match_fills(signals: Iterable, fills: list[Fill]) -> list[Match]:
    matches = []
    for signal in signals:
        mine = [f for f in fills if _belongs(signal, f)]
        if not mine:
            continue
        qty = sum((f.qty for f in mine), Decimal(0))
        avg = sum((f.qty * f.price for f in mine), Decimal(0)) / qty
        worst = signal.entry_high if signal.side == "long" else signal.entry_low
        sign = 1 if signal.side == "long" else -1
        matches.append(Match(signal.id, mine, qty, avg, (avg - worst) * sign / worst * 100))
    return matches


def off_plan(fills: list[Fill], matches: list[Match]) -> list[Fill]:
    """Fills that belong to no signal."""
    matched = [f for m in matches for f in m.fills]
    return [f for f in fills if f not in matched]
