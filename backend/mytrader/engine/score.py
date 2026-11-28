"""The 0-100 signal score, with the reasons shown on the card."""
from dataclasses import dataclass
from datetime import time
from decimal import Decimal

from mytrader.engine.indicators import NY
from mytrader.engine.regime import Regime
from mytrader.engine.risk import RiskPlan
from mytrader.engine.setups import MarketContext, Trigger
from mytrader.providers.yahoo_facts import Facts

BASE = 50
HIGH_RVOL = Decimal("3")
SWING_VOLUME_DAYS = 20
HIGH_REWARD_RISK = Decimal("2.5")
SHORT_IN_UPTREND_MIN = 65
OPENING_END = time(9, 35)
MIDDAY = (time(11, 30), time(13, 30))


@dataclass(frozen=True)
class Check:
    ok: bool
    text: str


@dataclass(frozen=True)
class Scored:
    score: int
    checklist: list[Check]


def _regime_points(trigger: Trigger, regime: Regime | None) -> tuple[int, Check | None]:
    if regime is None or regime.label == "Choppy":
        return 0, None
    with_trend = (regime.label == "Trend up") == (trigger.side == "long")
    if with_trend:
        return 15, Check(True, f"Market agrees: {regime.label.lower()}")
    return -15, Check(False, f"Against the market: {regime.label.lower()}")


def _last_close(ctx: MarketContext) -> Decimal | None:
    bars = ctx.bars_1m or ctx.daily
    return bars[-1].close if bars else None


def _volume_points(trigger: Trigger, ctx: MarketContext) -> tuple[int, Check | None]:
    ratio = ctx.rvol
    if trigger.style == "swing" and len(ctx.daily) > SWING_VOLUME_DAYS:
        past = ctx.daily[-SWING_VOLUME_DAYS - 1: -1]
        average = sum(b.volume for b in past) / Decimal(SWING_VOLUME_DAYS)
        ratio = ctx.daily[-1].volume / average if average else None
    if ratio is None or ratio < HIGH_RVOL:
        return 0, None
    return 10, Check(True, f"Relative volume {ratio:.1f}x")


def _strength_points(trigger: Trigger, ctx: MarketContext, spy: Decimal | None) -> tuple[int, Check | None]:
    last = _last_close(ctx)
    if spy is None or ctx.prior is None or last is None or not ctx.prior.close:
        return 0, None
    change = (last / ctx.prior.close - 1) * 100
    if (change > spy) == (trigger.side == "long") and change != spy:
        return 10, Check(True, "Stronger than SPY" if trigger.side == "long" else "Weaker than SPY")
    return 0, None


def _time_points(trigger: Trigger, ctx: MarketContext) -> tuple[int, Check | None]:
    if trigger.style != "intraday":
        return 0, None
    t = ctx.now.astimezone(NY).time()
    if t < OPENING_END:
        return -10, Check(False, "First 5 minutes are volatile")
    if MIDDAY[0] <= t < MIDDAY[1]:
        return -10, Check(False, "Midday trading is often choppy")
    return 0, None


def score(
    trigger: Trigger,
    plan: RiskPlan,
    ctx: MarketContext,
    regime: Regime | None,
    facts: Facts,
    spy_change_pct: Decimal | None = None,
    beating_backtest: bool = False,
) -> Scored | None:
    """None drops the signal: a short in an uptrend needs 80."""
    total = BASE
    checks = [Check(True, r) for r in trigger.reasons]
    parts = [
        _regime_points(trigger, regime),
        _volume_points(trigger, ctx),
        (10, Check(True, f"Reward to risk {plan.reward_risk:.1f}")) if plan.reward_risk >= HIGH_REWARD_RISK else (0, None),
        _strength_points(trigger, ctx, spy_change_pct),
        (5, Check(True, "Setup is beating its backtest")) if beating_backtest else (0, None),
        _time_points(trigger, ctx),
    ]
    for points, check in parts:
        total += points
        if check is not None:
            checks.append(check)
    total = max(0, min(100, total))
    if trigger.side == "short" and regime is not None and regime.label == "Trend up" and total < SHORT_IN_UPTREND_MIN:
        return None
    return Scored(total, checks)
