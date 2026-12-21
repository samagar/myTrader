"""The rules Autopilot trades by, kept as settings the user can change.

Only rules the code understands can be changed, each within safe limits. A post-mortem or a chat can
propose a change; nothing here is applied unless the user says so. Every change is logged."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import Engine, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.db import Base, session_scope
from mytrader.portfolio.tables import UtcDateTime

CATALOG: dict[str, dict] = {
    "orb_direction": {"label": "Day trades enter only on a range break in the direction Sonnet bet", "kind": "bool", "default": True},
    "gapdown_long_skip": {"label": "Skip long day trades on a stock gapping down while the market gaps down", "kind": "bool", "default": True},
    "gapdown_pct": {"label": "Gap-down size that counts for that rule", "kind": "number", "default": Decimal("2"), "min": Decimal("0.5"), "max": Decimal("10"), "unit": "%"},
    "orb_minutes": {"label": "Minutes of opening range to wait before a day trade (0 = no wait: day trades go in at the open on Sonnet's own levels)", "kind": "number", "default": Decimal("10"), "min": Decimal("5"), "max": Decimal("30"), "unit": "min", "allow_zero": True},
    "orb_until_minutes": {"label": "Give up on a day trade this long after the open", "kind": "number", "default": Decimal("90"), "min": Decimal("30"), "max": Decimal("240"), "unit": "min"},
    "orb_reward": {"label": "Day trade target as a multiple of its stop distance", "kind": "number", "default": Decimal("1.5"), "min": Decimal("1"), "max": Decimal("4"), "unit": "x"},
    "orb_min_width_pct": {"label": "Skip a range narrower than", "kind": "number", "default": Decimal("0.2"), "min": Decimal("0.05"), "max": Decimal("1"), "unit": "%"},
    "orb_max_width_pct": {"label": "Skip a range wider than", "kind": "number", "default": Decimal("4"), "min": Decimal("1"), "max": Decimal("10"), "unit": "%"},
    "day_stall_minutes": {"label": "Close a day trade that has not reached +0.3R after this long (0 = never)", "kind": "number", "default": Decimal("0"), "min": Decimal("0"), "max": Decimal("240"), "unit": "min", "allow_zero": True},
    "risk_pct": {"label": "Risk per trade, as a share of the account at the stop", "kind": "number", "default": Decimal("1"), "min": Decimal("0.25"), "max": Decimal("3"), "unit": "%"},
    "max_position_pct": {"label": "Largest single position, as a share of the account", "kind": "number", "default": Decimal("35"), "min": Decimal("10"), "max": Decimal("100"), "unit": "%"},
    "max_new_trades": {"label": "Most new trades in a day", "kind": "number", "default": Decimal("8"), "min": Decimal("1"), "max": Decimal("12"), "unit": ""},
}
DEFAULTS = {k: v["default"] for k, v in CATALOG.items()}


class AutopilotRule(Base):
    __tablename__ = "autopilot_rule"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String)


class AutopilotRuleLog(Base):
    __tablename__ = "autopilot_rule_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(UtcDateTime)
    key: Mapped[str] = mapped_column(String)
    old: Mapped[str] = mapped_column(String)
    new: Mapped[str] = mapped_column(String)
    reason: Mapped[str] = mapped_column(Text, default="")


def check(key: str, value) -> bool | Decimal:
    """The value in its proper type, or ValueError saying why it is refused."""
    spec = CATALOG.get(key)
    if spec is None:
        raise ValueError(f"'{key}' is not a rule that can be changed.")
    if spec["kind"] == "bool":
        if isinstance(value, bool):
            return value
        if str(value).strip().lower() in ("true", "on", "yes", "1"):
            return True
        if str(value).strip().lower() in ("false", "off", "no", "0"):
            return False
        raise ValueError(f"{spec['label']}: use on or off.")
    try:
        num = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{spec['label']}: '{value}' is not a number.") from None
    if num == 0 and spec.get("allow_zero"):
        return num
    if not (spec["min"] <= num <= spec["max"]):
        raise ValueError(f"{spec['label']}: must be between {spec['min']} and {spec['max']}.")
    return num


def show(key: str, value) -> str:
    spec = CATALOG[key]
    if spec["kind"] == "bool":
        return "on" if value else "off"
    if value == 0:
        return "no wait" if key == "orb_minutes" else "off"
    return f"{value.normalize():f}{spec.get('unit', '')}"


class RuleBook:
    def __init__(self, engine: Engine, clock) -> None:
        self._engine, self._clock = engine, clock
        Base.metadata.create_all(engine, tables=[AutopilotRule.__table__, AutopilotRuleLog.__table__])

    def values(self) -> dict:
        out = dict(DEFAULTS)
        with session_scope(self._engine) as s:
            for row in s.scalars(select(AutopilotRule)):
                if row.key in CATALOG:
                    try:
                        out[row.key] = check(row.key, row.value)
                    except ValueError:
                        pass  # a stored value that is no longer valid falls back to the default
        return out

    def set(self, key: str, value, reason: str = "") -> dict:
        new = check(key, value)
        old = self.values()[key]
        with session_scope(self._engine) as s:
            row = s.get(AutopilotRule, key)
            text = str(new).lower() if isinstance(new, bool) else str(new)
            if row is None:
                s.add(AutopilotRule(key=key, value=text))
            else:
                row.value = text
            s.add(AutopilotRuleLog(at=self._clock(), key=key, old=str(old), new=text, reason=" ".join(reason.split())[:300]))
        return {"key": key, "label": CATALOG[key]["label"], "from": show(key, old), "to": show(key, new)}

    def view(self) -> dict:
        vals = self.values()
        rules = [{"key": k, "label": c["label"], "kind": c["kind"], "value": show(k, vals[k]), "default": show(k, c["default"]),
                  "changed": vals[k] != c["default"]} for k, c in CATALOG.items()]
        with session_scope(self._engine) as s:
            log = [{"at": r.at, "key": r.key, "label": CATALOG.get(r.key, {}).get("label", r.key), "old": r.old, "new": r.new, "reason": r.reason}
                   for r in s.scalars(select(AutopilotRuleLog).order_by(AutopilotRuleLog.id.desc()).limit(10))]
        return {"rules": rules, "log": log}

    def for_prompt(self) -> str:
        """The adjustable rules, their keys and limits, for Sonnet to propose changes against."""
        vals = self.values()
        lines = []
        for k, c in CATALOG.items():
            span = "on/off" if c["kind"] == "bool" else f"{c['min']} to {c['max']}{c.get('unit', '')}"
            lines.append(f"{k}: {c['label']} (now {show(k, vals[k])}; allowed {span})")
        return "\n".join(lines)
