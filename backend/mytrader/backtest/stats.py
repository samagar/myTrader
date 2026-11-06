"""Summary statistics for a list of backtest or live results, in multiples of risk (R)."""
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class HasR(Protocol):
    r_multiple: Decimal


@dataclass(frozen=True)
class SetupStats:
    trades: int
    win_rate: Decimal
    avg_win_r: Decimal
    avg_loss_r: Decimal
    expectancy_r: Decimal
    max_drawdown_r: Decimal
    worst_half_r: Decimal = Decimal(0)  # the weaker of the period's two halves


def _mean(values: list[Decimal]) -> Decimal:
    return sum(values, Decimal(0)) / len(values) if values else Decimal(0)


def summarize(results: Iterable[HasR]) -> SetupStats:
    rs = [r.r_multiple for r in results]
    wins, losses = [r for r in rs if r > 0], [r for r in rs if r <= 0]
    total = peak = drawdown = Decimal(0)
    for r in rs:
        total += r
        peak = max(peak, total)
        drawdown = max(drawdown, peak - total)
    half = len(rs) // 2
    return SetupStats(
        trades=len(rs),
        win_rate=Decimal(len(wins)) / len(rs) if rs else Decimal(0),
        avg_win_r=_mean(wins),
        avg_loss_r=_mean(losses),
        expectancy_r=_mean(rs),
        max_drawdown_r=drawdown,
        worst_half_r=min(_mean(rs[:half]), _mean(rs[half:])) if half else Decimal(0),
    )
