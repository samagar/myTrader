"""When to alert. The dispatcher decides whether an alert may go out; this decides it should.

A goal, loss or PDT condition must hold on two syncs in a row, so one bad read cannot fire it.
Each fires once per New York day. The Robinhood alert fires once per expiry.
"""
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from mytrader.alerts.dispatcher import Alert, AlertDispatcher, Result
from mytrader.portfolio.goals import GoalsView

SYNCS_REQUIRED = 2
DONE: tuple[Result, ...] = ("sent", "cooldown")  # anything else is tried again on the next sync
CENT = Decimal("0.01")
# Alerts leave the Mac through ntfy, so this names no path, username or command. The command is
# in the local status and on the dashboard.
AUTH_EXPIRED = "Robinhood sign-in expired. Open the dashboard to reconnect."


def _pct(value: Decimal | None) -> str:
    return "unknown" if value is None else f"{value.quantize(CENT)}%"


def _goal_hit(g: GoalsView) -> Alert:
    return Alert(
        "goal-hit", "Goal hit, lock it in",
        f"Today is {_pct(g.today.actual_pct)} against a goal of {g.today.target_pct}%.",
    )


def _loss_limit(g: GoalsView) -> Alert:
    return Alert(
        "loss-limit", "Daily loss limit hit",
        f"Today is {_pct(g.today.actual_pct)}. Time to stop for the day.",
    )


def _pdt(g: GoalsView) -> Alert:
    return Alert("pdt-warning", "Equity is near the PDT line", "Equity is close to $25,000.")


@dataclass(frozen=True)
class _Rule:
    make: Callable[[GoalsView], Alert]
    holds: Callable[[GoalsView], bool]


RULES = (
    _Rule(_goal_hit, lambda g: g.alerts_allowed and g.goal_hit),
    _Rule(_loss_limit, lambda g: g.alerts_allowed and g.loss_limit_hit),
    _Rule(_pdt, lambda g: g.pdt_warning),
)


class AlertMonitor:
    def __init__(self, dispatcher: AlertDispatcher) -> None:
        self._dispatcher = dispatcher
        self._day: date | None = None
        self._streaks: dict[int, int] = {}
        self._fired: set[int] = set()
        self._expiry = 1
        self._expiry_alerted = False

    async def evaluate(self, goals: GoalsView, day: date) -> None:
        """Call after each successful sync."""
        if day != self._day:
            self._day = day
            self._streaks, self._fired = {}, set()
        for index, rule in enumerate(RULES):
            streak = self._streaks.get(index, 0) + 1 if rule.holds(goals) else 0
            self._streaks[index] = streak
            if streak >= SYNCS_REQUIRED and index not in self._fired:
                alert = replace(rule.make(goals), scope=day.isoformat())
                if await self._dispatcher.send(alert) in DONE:
                    self._fired.add(index)

    async def signal(self, signal) -> None:
        """Alerts leave the Mac through ntfy, so this names no symbol or amount."""
        await self._dispatcher.send(Alert(
            f"signal-{signal.id}", "New signal",
            f"New signal, score {signal.score}. Open the dashboard.",
        ))

    def sync_failed(self) -> None:
        """A sync with no reading breaks the run: the two must be next to each other."""
        self._streaks = {}

    async def auth_expired(self) -> None:
        if self._expiry_alerted:
            return
        alert = Alert(
            "robinhood-auth", "Robinhood needs you to sign in", AUTH_EXPIRED, "critical",
            str(self._expiry),
        )
        self._expiry_alerted = await self._dispatcher.send(alert) in DONE

    def auth_ok(self) -> None:
        """Robinhood answered, so the next AuthExpired is a new expiry."""
        if self._expiry_alerted:
            self._expiry_alerted = False
            self._expiry += 1
