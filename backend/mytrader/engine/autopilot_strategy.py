"""Named approaches Autopilot can trade by, and which one runs on which day.

A strategy only ever holds Autopilot back: it can switch day trades off or shrink risk and size, never
loosen a rule. Each day's plan records the strategy it ran under, so results can be told apart later."""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation

from sqlalchemy import DateTime, Engine, Integer, String, Text, select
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


CUSTOM_PREFIX = "custom-"


class CustomRow(Base):
    """A strategy you wrote yourself, kept with Sonnet's review of it."""
    __tablename__ = "autopilot_custom_strategy"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    styles: Mapped[str] = mapped_column(String(12))
    risk_factor: Mapped[str] = mapped_column(String(8))
    max_new_trades: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_position_pct: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def validate_draft(d: dict) -> dict:
    """The strategy as it will be kept, or ValueError saying what is wrong. A strategy can only hold Autopilot
    back (fewer styles, less risk, fewer trades, smaller positions), never loosen a rule."""
    name = " ".join(str(d.get("name", "")).split())
    if not 2 <= len(name) <= 40:
        raise ValueError("Give it a name of 2 to 40 characters.")
    description = " ".join(str(d.get("description", "")).split())
    if not 20 <= len(description) <= 600:
        raise ValueError("Describe how it should trade in 20 to 600 characters.")
    styles = [x for x in ("day", "swing") if x in (d.get("styles") or [])]
    if not styles:
        raise ValueError("Pick day trades, swing trades, or both.")
    try:
        factor = Decimal(str(d.get("risk_factor", "1")))
    except InvalidOperation:
        raise ValueError("Risk must be a number.") from None
    if not Decimal("0.25") <= factor <= 1:
        raise ValueError("Risk can be 25% to 100% of the usual.")
    out: dict = {"name": name, "description": description, "styles": styles, "risk_factor": factor, "max_new_trades": None, "max_position_pct": None}
    for key, lo, hi, label in (("max_new_trades", 1, 8, "New trades a day"), ("max_position_pct", 5, 35, "Position size")):
        v = d.get(key)
        if v in (None, ""):
            continue
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError(f"{label} must be a whole number.") from None
        if not lo <= n <= hi:
            raise ValueError(f"{label} can be {lo} to {hi}.")
        out[key] = n
    return out


def _spec(row: CustomRow) -> dict:
    spec: dict = {"name": row.name, "note": row.description, "styles": tuple(row.styles.split(",")), "custom": True, "review": row.review}
    factor = Decimal(row.risk_factor)
    if factor < 1:
        spec["risk_factor"] = factor
    if row.max_new_trades is not None:
        spec["max_new_trades"] = row.max_new_trades
    if row.max_position_pct is not None:
        spec["max_position_pct"] = row.max_position_pct
    return spec


class CustomStrategies:
    """Strategies you wrote. They join the built-in ones, so the schedule and Autopilot treat them alike."""

    def __init__(self, engine: Engine, clock: Callable[[], datetime]) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[CustomRow.__table__])
        self.load()

    def load(self) -> None:
        for k in [k for k in STRATEGIES if k.startswith(CUSTOM_PREFIX)]:
            del STRATEGIES[k]
        with session_scope(self._engine) as s:
            for row in s.scalars(select(CustomRow).order_by(CustomRow.created_at)):
                STRATEGIES[row.id] = _spec(row)

    def create(self, draft: dict, review: str) -> str:
        clean = validate_draft(draft)
        with session_scope(self._engine) as s:
            taken = {r.id for r in s.scalars(select(CustomRow))}
            names = {r.name.lower() for r in s.scalars(select(CustomRow))} | {v["name"].lower() for k, v in STRATEGIES.items() if not k.startswith(CUSTOM_PREFIX)}
            if clean["name"].lower() in names:
                raise ValueError("A strategy with that name already exists.")
            n = 1
            while f"{CUSTOM_PREFIX}{n}" in taken:
                n += 1
            sid = f"{CUSTOM_PREFIX}{n}"
            s.add(CustomRow(id=sid, name=clean["name"], description=clean["description"], styles=",".join(clean["styles"]),
                            risk_factor=str(clean["risk_factor"]), max_new_trades=clean["max_new_trades"],
                            max_position_pct=clean["max_position_pct"], review=" ".join(str(review).split())[:1200],
                            created_at=self._clock().astimezone(timezone.utc)))
        self.load()
        return sid

    def delete(self, sid: str) -> bool:
        if not sid.startswith(CUSTOM_PREFIX):
            return False
        with session_scope(self._engine) as s:
            row = s.get(CustomRow, sid)
            if row is None:
                return False
            s.delete(row)
        self.load()
        return True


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


SPAN_DAYS = {"today": 0, "week": 6, "month": 29}


def _closed_on(r: dict) -> date | None:
    at = r.get("closed_at")
    if isinstance(at, str):
        try:
            at = datetime.fromisoformat(at)
        except ValueError:
            return None
    if not isinstance(at, datetime):
        return None
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(ZoneInfo("America/New_York")).date()


def describe(book: StrategyBook, closed: list[dict], days: list[dict], today: date, span: str = "all") -> dict:
    """Everything the Strategy page needs: each strategy with its record, and the schedule.
    `span` (today, week, month or all) limits the records to trades that closed in that window."""
    owner = trade_strategies(days)
    if span in SPAN_DAYS:
        first = today - timedelta(days=SPAN_DAYS[span])
        closed = [r for r in closed if (d := _closed_on(r)) is not None and d >= first]
    sched = book.view(today)
    items = []
    for sid, spec in STRATEGIES.items():
        mine = [r for r in closed if owner.get(r["id"], DEFAULT) == sid]
        items.append({"id": sid, "name": spec["name"], "note": spec["note"], "active_today": sid == sched["today"], "custom": bool(spec.get("custom")),
                      "review": spec.get("review"), "styles": list(spec["styles"]), "stats": stats(mine),
                      "limits": {"risk_factor": spec.get("risk_factor"), "max_new_trades": spec.get("max_new_trades"), "max_position_pct": spec.get("max_position_pct")}})
    return {"strategies": items, "schedule": sched}


class RunRow(Base):
    """One "run now" of a strategy on the practice account, kept with its summary of the orders placed."""
    __tablename__ = "strategy_run"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    strategy: Mapped[str] = mapped_column(String(24))
    payload: Mapped[str] = mapped_column(Text)


class RunBook:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        Base.metadata.create_all(engine, tables=[RunRow.__table__])

    def add(self, run: dict) -> dict:
        ran = run["ran_at"].astimezone(timezone.utc)
        with session_scope(self._engine) as s:
            row = RunRow(ran_at=ran, strategy=run["strategy"], payload=json.dumps({k: v for k, v in run.items() if k != "ran_at"}, default=str))
            s.add(row)
            s.flush()
            return {**run, "id": row.id}

    def recent(self, strategy: str | None = None, limit: int = 10) -> list[dict]:
        with session_scope(self._engine) as s:
            q = select(RunRow).order_by(RunRow.id.desc()).limit(limit)
            if strategy:
                q = q.where(RunRow.strategy == strategy)
            out = []
            for r in s.scalars(q):
                made = r.ran_at if r.ran_at.tzinfo else r.ran_at.replace(tzinfo=timezone.utc)
                out.append({**json.loads(r.payload), "id": r.id, "ran_at": made})
            return out
