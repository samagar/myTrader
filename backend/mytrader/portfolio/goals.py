"""Goals tracker: pure calculation over the daily P&L history.

Unknown is never zero. A missing number stays None and is reported as such; sessions with
no usable result are counted in `missing_days` instead of being summed as 0. Money stays
Decimal and is never rounded here.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from mytrader.config import Settings
from mytrader.portfolio.calendar import sessions_between, xnys

Pace = Literal["ahead", "on_track", "behind"]
PACE_TOLERANCE = Decimal("0.10")
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class DayResult:
    day: date
    pnl: Decimal | None  # None only for calendar entries of sessions with no row
    pct: Decimal | None
    complete: bool = True


@dataclass(frozen=True)
class GoalProgress:
    name: str
    actual_pct: Decimal | None
    target_pct: Decimal
    actual_usd: Decimal | None
    target_usd: Decimal | None
    progress: Decimal | None  # actual / target; 1 means the target is met
    pace: Pace | None  # None when there is nothing known to compare
    trading_day: int
    trading_days_total: int
    missing_days: int = 0
    has_estimates: bool = False


@dataclass(frozen=True)
class GoalsView:
    today: GoalProgress
    week: GoalProgress
    month: GoalProgress
    today_known: bool
    alerts_allowed: bool  # known, complete and a live session: the only time to fire alerts
    goal_hit: bool
    loss_limit_hit: bool
    loss_limit_used_usd: Decimal | None
    loss_limit_usd: Decimal | None
    pdt_warning: bool
    calendar: list[DayResult]


def from_rows(rows) -> list[DayResult]:
    """Build history from daily_pnl rows."""
    return [DayResult(r.day, r.pnl, r.pct, r.complete) for r in rows]


def _is_session(day: date) -> bool:
    return bool(xnys().is_session(day.isoformat()))


def _reference_day(today: date) -> date:
    return xnys().date_to_session(today.isoformat(), direction="previous").date()


def _pace(actual: Decimal, target: Decimal, known: int, total: int) -> Pace:
    expected = target * known / total
    margin = abs(expected) * PACE_TOLERANCE
    if actual > expected + margin:
        return "ahead"
    if actual < expected - margin:
        return "behind"
    return "on_track"


def _ratio(actual: Decimal | None, target: Decimal) -> Decimal | None:
    if actual is None or target == 0:
        return None
    return actual / target


def _period(
    name: str,
    target_pct: Decimal,
    equity: Decimal | None,
    sessions: list[date],
    ref: date,
    results: dict[date, DayResult],
) -> GoalProgress:
    elapsed = [s for s in sessions if s <= ref]
    known = [r for s in elapsed if (r := results.get(s)) and r.pct is not None]
    actual_pct = sum((r.pct for r in known), Decimal(0)) if known else None
    actual_usd = sum((r.pnl for r in known), Decimal(0)) if known else None
    return GoalProgress(
        name=name,
        actual_pct=actual_pct,
        target_pct=target_pct,
        actual_usd=actual_usd,
        target_usd=None if equity is None else equity * target_pct / HUNDRED,
        progress=_ratio(actual_pct, target_pct),
        pace=None if actual_pct is None else _pace(actual_pct, target_pct, len(elapsed), len(sessions)),
        trading_day=len(elapsed),
        trading_days_total=len(sessions),
        missing_days=len(elapsed) - len(known),
        has_estimates=any(not r.complete for r in known),
    )


def compute_goals(
    history: list[DayResult],
    today_pnl: Decimal | None,
    equity_start: Decimal | None,
    today: date,
    settings: Settings,
    today_complete: bool = True,
    force_today: bool = False,
) -> GoalsView:
    """`force_today` takes `today_pnl` as the latest session's result even when today is not a session
    (used when the figures come from your Day accounts, which keep their last change over a weekend)."""
    goals, risk = settings.goals, settings.risk
    session = _is_session(today)
    live = session or force_today
    ref = _reference_day(today)
    results = {r.day: r for r in history}

    equity = equity_start if equity_start is not None and equity_start > 0 else None
    # goals set in dollars are turned into the percent of the account they stand for
    daily_pct = goals.daily_pct
    limit_pct = risk.daily_loss_limit_pct
    if equity is not None:
        if goals.daily_usd is not None:
            daily_pct = goals.daily_usd / equity * HUNDRED
        if risk.daily_loss_limit_usd is not None:
            limit_pct = risk.daily_loss_limit_usd / equity * HUNDRED
    if live:
        # today's number comes from the live figures; a stored row for today may be stale
        if today_pnl is not None and equity is not None:
            results[ref] = DayResult(ref, today_pnl, today_pnl / equity * HUNDRED, today_complete)
        else:
            results.pop(ref, None)
    # off-session the last trading day's stored result is what is shown

    shown = results.get(ref)
    known = shown is not None and shown.pct is not None
    pct = shown.pct if known else None
    pnl = shown.pnl if known else None
    estimate = known and not shown.complete

    month_sessions = sessions_between(ref.replace(day=1), _month_end(ref))
    week_start = ref - timedelta(days=ref.weekday())
    week_sessions = sessions_between(week_start, week_start + timedelta(days=6))

    today_progress = GoalProgress(
        name="today",
        actual_pct=pct,
        target_pct=daily_pct,
        actual_usd=pnl,
        target_usd=goals.daily_usd if goals.daily_usd is not None else (None if equity is None else equity * daily_pct / HUNDRED),
        progress=_ratio(pct, daily_pct),
        pace=None if pct is None else _pace(pct, daily_pct, 1, 1),
        trading_day=1,
        trading_days_total=1,
        missing_days=0 if known else 1,
        has_estimates=estimate,
    )

    calendar = [
        results.get(s) or DayResult(s, None, None, False) for s in month_sessions if s <= ref
    ]
    limit = limit_pct
    return GoalsView(
        today=today_progress,
        week=_period("week", goals.weekly_pct, equity, week_sessions, ref, results),
        month=_period("month", goals.monthly_pct, equity, month_sessions, ref, results),
        today_known=known,
        alerts_allowed=known and session and shown.complete,
        goal_hit=known and pct >= daily_pct,
        loss_limit_hit=known and pct <= -limit,
        loss_limit_used_usd=None if pnl is None else max(Decimal(0), -pnl),
        loss_limit_usd=risk.daily_loss_limit_usd if risk.daily_loss_limit_usd is not None else (None if equity is None else equity * limit / HUNDRED),
        pdt_warning=equity_start is not None and equity_start < risk.pdt_warn_equity,
        calendar=calendar,
    )


def _month_end(day: date) -> date:
    first_next = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first_next - timedelta(days=1)
