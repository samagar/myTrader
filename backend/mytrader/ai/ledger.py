"""AI usage ledger: what each call cost, and whether the monthly budget allows another."""
import logging
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from mytrader.config import Settings
from mytrader.db import Base, session_scope
from mytrader.portfolio.tables import DecimalText, UtcDateTime

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
MTOK = Decimal(1_000_000)


class AiUsage(Base):
    __tablename__ = "ai_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(UtcDateTime, index=True)
    feature: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost: Mapped[Decimal] = mapped_column(DecimalText)
    latency_ms: Mapped[int] = mapped_column(Integer)


@dataclass(frozen=True)
class AiTotals:
    """today/week/month are New York calendar periods (week starts Monday). by_feature and
    by_model cover the current month."""

    today: Decimal
    week: Decimal
    month: Decimal
    by_feature: dict[str, Decimal]
    by_model: dict[str, Decimal]
    budget_usd: Decimal
    budget_used_pct: Decimal


class AiLedger:
    def __init__(self, engine: Engine, settings: Settings, clock: Callable[[], datetime]):
        self.engine = engine
        self.cfg = settings.ai
        self.clock = clock
        Base.metadata.create_all(engine, tables=[AiUsage.__table__])

    def cost_of(self, model: str, input_tokens: int, output_tokens: int) -> Decimal:
        price = self.cfg.prices.get(model)
        if price is None:
            log.warning("no price configured for model %r; recording cost 0", model)
            return Decimal("0")
        return (
            Decimal(input_tokens) * price.input_per_mtok + Decimal(output_tokens) * price.output_per_mtok
        ) / MTOK

    def record(self, feature: str, model: str, input_tokens: int, output_tokens: int,
               latency_ms: int) -> Decimal:
        cost = self.cost_of(model, input_tokens, output_tokens)
        with session_scope(self.engine) as s:
            s.add(AiUsage(ts=self.clock().astimezone(timezone.utc), feature=feature, model=model,
                          input_tokens=input_tokens, output_tokens=output_tokens, cost=cost,
                          latency_ms=latency_ms))
        return cost

    def totals(self) -> AiTotals:
        now = self.clock().astimezone(NY)
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week = day - timedelta(days=day.weekday())
        month = day.replace(day=1)
        with session_scope(self.engine) as s:
            rows = s.execute(
                select(AiUsage.ts, AiUsage.feature, AiUsage.model, AiUsage.cost)
                .where(AiUsage.ts >= min(week, month).astimezone(timezone.utc))
            ).all()
        today = wk = mo = Decimal("0")
        by_feature: dict[str, Decimal] = defaultdict(Decimal)
        by_model: dict[str, Decimal] = defaultdict(Decimal)
        for ts, feature, model, cost in rows:
            local = ts.astimezone(NY)
            if local >= day:
                today += cost
            if local >= week:
                wk += cost
            if local >= month:
                mo += cost
                by_feature[feature] += cost
                by_model[model] += cost
        budget = self.cfg.monthly_budget_usd
        pct = mo / budget * 100 if budget > 0 else Decimal("0")
        return AiTotals(today, wk, mo, dict(by_feature), dict(by_model), budget, pct)

    def can_spend(self) -> Literal["ok", "warn", "paused"]:
        t = self.totals()
        if t.budget_usd <= 0:
            return "paused"
        if t.budget_used_pct >= self.cfg.pause_pct:
            return "paused"
        if t.budget_used_pct >= self.cfg.warn_pct:
            return "warn"
        return "ok"
