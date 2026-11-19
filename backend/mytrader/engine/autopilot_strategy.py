"""Named approaches Autopilot can trade by, and which one runs on which day.

A strategy only ever holds Autopilot back: it can switch day trades off or shrink risk and size, never
loosen a rule. Each day's plan records the strategy it ran under, so results can be told apart later."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import Engine, String, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope

DEFAULT = "orb"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri")

STRATEGIES: dict[str, dict] = {
    "orb": {
        "name": "Opening range plus trend",
        "note": "Swing trades at the open. Day trades wait for the opening range, then enter on a break in Sonnet's direction.",
        "styles": ("day", "swing"),
    },
    "swing": {
        "name": "Swing only",
        "note": "No day trades. Swing trades are entered at the open and held up to 5 sessions.",
        "styles": ("swing",),
    },
    "defensive": {
        "name": "Defensive",
        "note": "Half the usual risk, at most 4 new trades, and no position over 20% of the account.",
        "styles": ("day", "swing"),
        "risk_factor": Decimal("0.5"),
        "max_new_trades": 4,
        "max_position_pct": 20,
    },
}


class ScheduleRow(Base):
    __tablename__ = "autopilot_schedule"

    key: Mapped[str] = mapped_column(String, primary_key=True)  # "default", "mon".."fri", or a date
    strategy: Mapped[str] = mapped_column(String)


def tighten(rules: dict, strategy: str) -> dict:
    """The rules a strategy trades by: the rule book's values, held back further where the strategy says so."""
    spec = STRATEGIES.get(strategy) or STRATEGIES[DEFAULT]
    out = dict(rules)
    if "risk_factor" in spec:
        out["risk_pct"] = max(Decimal("0.25"), out["risk_pct"] * spec["risk_factor"])
    if "max_new_trades" in spec:
        out["max_new_trades"] = min(out["max_new_trades"], Decimal(spec["max_new_trades"]))
    if "max_position_pct" in spec:
        out["max_position_pct"] = min(out["max_position_pct"], Decimal(spec["max_position_pct"]))
    return out


def styles_for(strategy: str) -> set[str]:
    return set((STRATEGIES.get(strategy) or STRATEGIES[DEFAULT])["styles"])


class StrategyBook:
    """Which strategy runs on a given day: a date beats a weekday, and a weekday beats the default."""

    def __init__(self, engine: Engine, clock) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[ScheduleRow.__table__])

    def _all(self) -> dict[str, str]:
        with session_scope(self._engine) as s:
            return {r.key: r.strategy for r in s.scalars(select(ScheduleRow))}

    def for_day(self, day: date) -> str:
        rows = self._all()
        pick = rows.get(day.isoformat()) or (rows.get(WEEKDAYS[day.weekday()]) if day.weekday() < 5 else None) or rows.get("default")
        return pick if pick in STRATEGIES else DEFAULT

    def set(self, when: str, strategy: str) -> None:
        """`when` is "default", a weekday name (mon to fri), or a date. Raises ValueError for anything else."""
        if strategy not in STRATEGIES:
            raise ValueError("Unknown strategy.")
        key = when.lower().strip()
        if key not in ("default", *WEEKDAYS):
            try:
                key = date.fromisoformat(key).isoformat()
            except ValueError:
                raise ValueError("Use default, a weekday (mon to fri), or a date.") from None
            if date.fromisoformat(key) < self._clock().date():
                raise ValueError("That day has already passed.")
        with session_scope(self._engine) as s:
            row = s.get(ScheduleRow, key)
            if row is None:
                s.add(ScheduleRow(key=key, strategy=strategy))
            else:
                row.strategy = strategy

    def clear(self, when: str) -> None:
        with session_scope(self._engine) as s:
            row = s.get(ScheduleRow, when.lower().strip())
            if row is not None:
                s.delete(row)

    def view(self, today: date) -> dict:
        rows = self._all()
        today_id = self.for_day(today)
        return {
            "default": rows.get("default") if rows.get("default") in STRATEGIES else DEFAULT,
            "weekdays": [rows.get(w) if rows.get(w) in STRATEGIES else None for w in WEEKDAYS],
            "days": sorted(({"day": k, "strategy": v} for k, v in rows.items() if k[:2] == "20" and k >= today.isoformat()), key=lambda r: r["day"]),
            "today": today_id,
        }


def trade_strategies(days: list[dict]) -> dict[int, str]:
    """Which strategy each Autopilot trade was opened under, from the day records that placed it."""
    out: dict[int, str] = {}
    for d in days:
        sid = (d.get("plan") or {}).get("strategy") or DEFAULT
        for r in d.get("results") or []:
            if r.get("trade_id") is not None and r.get("ok"):
                out[int(r["trade_id"])] = sid
    return out


def stats(rows: list[dict]) -> dict:
    """Plain numbers for a set of closed trades, oldest first by close time."""
    done = sorted((r for r in rows if r.get("pnl") is not None and r.get("closed_at") is not None), key=lambda r: r["closed_at"])
    pnls = [Decimal(r["pnl"]) for r in done]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    curve, running, peak, worst = [], Decimal(0), Decimal(0), Decimal(0)
    for p in pnls:
        running += p
        peak = max(peak, running)
        worst = min(worst, running - peak)
        curve.append(running)
    rs = [Decimal(r["r_multiple"]) for r in done if r.get("r_multiple") is not None]
    return {
        "trades": len(done),
        "win_rate": (Decimal(len(wins)) / len(done)).quantize(Decimal("0.001")) if done else None,
        "net": sum(pnls, Decimal(0)),
        "profit_factor": (sum(wins, Decimal(0)) / -sum(losses, Decimal(0))).quantize(Decimal("0.01")) if losses and wins else None,
        "max_drawdown": worst,
        "expectancy_r": (sum(rs, Decimal(0)) / len(rs)).quantize(Decimal("0.01")) if rs else None,
        "curve": curve[-40:],
    }


def describe(book: StrategyBook, closed: list[dict], days: list[dict], today: date) -> dict:
    """Everything the Strategy page needs: each strategy with its record, and the schedule."""
    owner = trade_strategies(days)
    sched = book.view(today)
    items = []
    for sid, spec in STRATEGIES.items():
        mine = [r for r in closed if owner.get(r["id"], DEFAULT) == sid]
        items.append({"id": sid, "name": spec["name"], "note": spec["note"], "active_today": sid == sched["today"], **{"stats": stats(mine)}})
    return {"strategies": items, "schedule": sched}
