"""The risk plan every signal must carry, or no signal. Refuses rather than guesses."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_FLOOR, Decimal

from mytrader.config import Settings
from mytrader.engine.indicators import NY
from mytrader.engine.setups import MarketContext, Trigger
from mytrader.portfolio.calendar import next_sessions, session_close
from mytrader.providers.yahoo_facts import Facts

MIN_PRICE = Decimal("5")
MIN_TARGET = Decimal("0.02")
MIN_REWARD_RISK = Decimal("2")
ZONE_PCT = Decimal("0.0035")
ZONE_ATR = Decimal("0.1")
STOP_ATR = Decimal("0.1")
INVALIDATE_ATR = Decimal("0.25")
MAX_TARGET_ATR = {"intraday": Decimal("2"), "swing": Decimal("5")}  # is the move realistic?
ENTRY_WINDOW = timedelta(minutes=15)
SWING_SESSIONS = 5
SSR_DROP = Decimal("0.10")
SQUEEZE_SHORT_PCT = Decimal("15")
SQUEEZE_FLOAT = Decimal("50000000")
SQUEEZE_STOP = Decimal("0.75")


@dataclass(frozen=True)
class RiskPlan:
    entry_low: Decimal
    entry_high: Decimal
    stop: Decimal
    target: Decimal
    reward_risk: Decimal
    shares: int
    risk_usd: Decimal
    valid_until: datetime
    invalidate_price: Decimal
    warnings: list[str]


def _price(ctx: MarketContext) -> Decimal | None:
    if ctx.bars_1m:
        return ctx.bars_1m[-1].close
    return ctx.daily[-1].close if ctx.daily else None


def _ssr_active(ctx: MarketContext) -> bool:
    """Reg SHO: down 10% or more from the prior close, today or on the prior session."""
    today = ctx.now.astimezone(NY).date()
    low = min((b.low for b in ctx.bars_1m), default=None)
    if low is not None and ctx.prior is not None and low <= ctx.prior.close * (1 - SSR_DROP):
        return True
    past = [b for b in ctx.daily if b.ts.astimezone(NY).date() < today]
    return len(past) >= 2 and past[-1].low <= past[-2].close * (1 - SSR_DROP)


def _earnings_in_window(ctx: MarketContext, facts: Facts) -> bool:
    if facts.next_earnings is None:
        return False
    today = ctx.now.astimezone(NY).date()
    return today <= facts.next_earnings <= next_sessions(today, SWING_SESSIONS)[-1]


def _squeeze_risk(facts: Facts) -> bool:
    return (
        facts.short_pct is not None and facts.float_shares is not None
        and facts.short_pct >= SQUEEZE_SHORT_PCT and facts.float_shares < SQUEEZE_FLOAT
    )


def _valid_until(trigger: Trigger, ctx: MarketContext) -> datetime | None:
    today = ctx.now.astimezone(NY).date()
    if trigger.style == "swing":
        return session_close(next_sessions(today, 1)[0])
    close = session_close(today)
    return None if close is None else min(ctx.now + ENTRY_WINDOW, close)


def plan_trade(
    trigger: Trigger,
    ctx: MarketContext,
    equity: Decimal | None,
    facts: Facts,
    settings: Settings,
    spread_pct: Decimal | None = None,
) -> RiskPlan | None:
    price, atr = _price(ctx), ctx.atr
    if not equity or equity <= 0 or price is None or atr is None or price <= MIN_PRICE:
        return None
    if spread_pct is not None and spread_pct > settings.signals.max_spread_pct:
        return None
    long, swing = trigger.side == "long", trigger.style == "swing"
    if not long and _ssr_active(ctx):
        return None
    if swing and not settings.signals.allow_swing_into_earnings and _earnings_in_window(ctx, facts):
        return None

    sign = Decimal(1) if long else Decimal(-1)  # the direction of profit
    width = max(trigger.level * ZONE_PCT, atr * ZONE_ATR)
    worst = trigger.level + sign * width
    stop = trigger.stop_ref - sign * atr * STOP_ATR
    risk = (worst - stop) * sign
    if risk <= 0:
        return None

    warnings = ["Confirm it's tradable in Robinhood"]
    if spread_pct is None:
        warnings.append("Spread not checked")
    if not long:
        warnings.append("Confirm you can borrow before entering")
        if _squeeze_risk(facts):
            risk *= SQUEEZE_STOP
            stop = worst + risk
            warnings.append("Squeeze risk: high short interest on a small float, stop tightened")
        if swing:
            warnings.append("Overnight gap risk on a short held past the close")

    distance = max(worst * MIN_TARGET, risk * MIN_REWARD_RISK)
    if distance > atr * MAX_TARGET_ATR[trigger.style]:
        return None
    invalidate = worst + sign * atr * INVALIDATE_ATR
    if not swing and (price - invalidate) * sign >= 0:
        return None  # already ran away; the entry is gone
    shares = int((equity * settings.signals.risk_per_trade_pct / 100 / risk).to_integral_value(ROUND_FLOOR))
    valid_until = _valid_until(trigger, ctx)
    if shares < 1 or valid_until is None:
        return None
    return RiskPlan(
        entry_low=min(trigger.level, worst),
        entry_high=max(trigger.level, worst),
        stop=stop,
        target=worst + sign * distance,
        reward_risk=distance / risk,
        shares=shares,
        risk_usd=risk * shares,
        valid_until=valid_until,
        invalidate_price=invalidate,
        warnings=warnings,
    )
