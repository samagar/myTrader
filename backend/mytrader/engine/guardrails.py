"""Discipline rules. They only ever hold back: a red day never loosens or raises anything."""
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from typing import Literal

from mytrader.config import Settings
from mytrader.engine.indicators import NY
from mytrader.portfolio.calendar import is_market_open

BREAK_AFTER_LOSSES = 2
OPENING_END = time(9, 35)
MIDDAY = (time(11, 30), time(13, 30))
State = Literal["open", "a_plus_only", "paused", "unknown", "stale"]


@dataclass(frozen=True)
class Guard:
    state: State
    reasons: list[str]
    trades_today: int
    max_trades: int
    loss_used_usd: Decimal | None
    loss_limit_usd: Decimal | None
    streak_losses: int
    time_warning: str | None


def _streak(taken: list) -> int:
    """Losses in a row, newest first, among the trades that have finished."""
    finished = [s for s in taken if s.r_multiple is not None]
    streak = 0
    for signal in reversed(finished):
        if signal.r_multiple >= 0:
            break
        streak += 1
    return streak


def _time_warning(now: datetime) -> str | None:
    if not is_market_open(now):
        return None
    t = now.astimezone(NY).time()
    if t < OPENING_END:
        return "First 5 minutes are volatile"
    if MIDDAY[0] <= t < MIDDAY[1]:
        return "Midday trading is often choppy"
    return None


def evaluate(goals, store, now: datetime, settings: Settings, data_ok: bool = True) -> Guard:
    taken = store.taken_today()
    limit = settings.signals.max_trades_per_day
    streak = _streak(taken)
    reasons: list[str] = []
    state: State = "open"
    if not goals.today_known:
        state = "unknown"
        reasons.append("Day P&L is unknown, so the loss limit can't be checked")
    elif goals.goal_hit:
        state = "a_plus_only"
        reasons.append("Goal hit, lock it in: only A+ signals from here")
    if goals.today_known and not goals.alerts_allowed:
        reasons.append("Day P&L is an estimate, so goal and loss alerts are off")
    if not data_ok:
        state = "stale"
        reasons.insert(0, "Market data is out of date, so no new signals")
    if goals.today_known and goals.loss_limit_hit:
        state = "paused"
        reasons.insert(0, "Daily loss limit reached")
    if len(taken) >= limit:
        state = "paused"
        reasons.insert(0, f"{limit} trades taken today")
    if streak >= BREAK_AFTER_LOSSES:
        reasons.append("Take a break")
    return Guard(
        state, reasons, len(taken), limit, goals.loss_limit_used_usd, goals.loss_limit_usd,
        streak, _time_warning(now),
    )
