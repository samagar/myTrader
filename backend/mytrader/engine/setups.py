"""Launch trading setups: pure functions of a MarketContext, plus the one context builder.

A setup never keeps state. "Once per symbol per session" is enforced by the store and caller;
here a trigger fires only on the bar that first satisfies its rule (the prior bar did not), so
a setup does not repeat on every following minute."""
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from mytrader.engine.indicators import (
    CLOSE,
    NY,
    OPEN,
    DayLevels,
    atr,
    opening_range,
    prior_day_levels,
    relative_volume,
    session_vwap,
)
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close

ORB_MINUTES = 15
ORB_MIN_RVOL = Decimal("1.5")
VWAP_MIN_RVOL = Decimal("1.2")
VWAP_LOOKBACK = 10
VWAP_MIN_OTHER_SIDE = 3
VWAP_CONFIRM_BARS = 2
BASE_SESSIONS = 20
BASE_MAX_WIDTH = Decimal("0.08")
BASE_MIN_VOLUME_MULT = Decimal("1.5")
RVOL_MIN_SESSIONS = 5  # fewer prior sessions than this and rvol is unknown
RVOL_MAX_SESSIONS = 20
ATR_PERIOD = 14

# Prior sessions' cumulative volume by minute, from the SAME feed as the 1-minute bars (IEX with
# IEX, SIP with SIP; mixing feeds makes rvol meaningless). Outer key: the session date. Inner key:
# minutes since the 9:30 open (0 is the 9:30 bar). Value: shares traded from the open through the
# end of that minute bar. A session missing the needed minute is skipped, never guessed.
VolumeHistory = Mapping[date, Mapping[int, int]]


@dataclass(frozen=True)
class MarketContext:
    symbol: str
    now: datetime
    bars_1m: list[Bar]  # today's regular-session bars; setups ignore any after `now`
    daily: list[Bar]  # completed daily bars, oldest first
    prior: DayLevels | None  # high/low/close of the last session before today
    vwap: Decimal | None  # session VWAP as of `now`
    rvol: Decimal | None  # relative volume as of `now`; None with too little history
    atr: Decimal | None  # daily ATR(14)
    prior_rvol: Decimal | None = None  # rvol as of the bar before the latest one


@dataclass(frozen=True)
class Trigger:
    setup: str
    style: Literal["intraday", "swing"]
    side: Literal["long", "short"]
    level: Decimal
    stop_ref: Decimal
    reasons: list[str]


def _minute_offset(ts: datetime) -> int:
    t = ts.astimezone(NY)
    return (t.hour * 60 + t.minute) - (OPEN.hour * 60 + OPEN.minute)


def _session_bars(bars: list[Bar], now: datetime) -> list[Bar]:
    """Today's (in New York) regular-session bars at or before `now`, oldest first."""
    today = now.astimezone(NY).date()
    out = []
    for b in bars:
        t = b.ts.astimezone(NY)
        if b.ts <= now and t.date() == today and OPEN <= t.time() < CLOSE:
            out.append(b)
    return sorted(out, key=lambda b: b.ts)


def _completed_daily(daily: list[Bar], now: datetime) -> list[Bar]:
    """Daily bars whose session has ended by `now`; today's bar only once the session has closed."""
    today = now.astimezone(NY).date()
    out = []
    for b in daily:
        d = b.ts.astimezone(NY).date()
        if d < today:
            out.append(b)
        elif d == today:
            end = session_close(d)
            if end is not None and now >= end:
                out.append(b)
    return sorted(out, key=lambda b: b.ts)


def _rvol(bars: list[Bar], now: datetime, history: VolumeHistory) -> Decimal | None:
    """Relative volume as of the last of `bars` (today's), against sessions before today."""
    if not bars:
        return None
    today = now.astimezone(NY).date()
    minute = _minute_offset(bars[-1].ts)
    today_cum = sum(b.volume for b in bars if _minute_offset(b.ts) <= minute)
    days = sorted((d for d in history if d < today), reverse=True)[:RVOL_MAX_SESSIONS]
    same_minute = [history[d][minute] for d in days if minute in history[d]]
    if len(same_minute) < RVOL_MIN_SESSIONS:
        return None
    return relative_volume(today_cum, same_minute)


def build_context(
    symbol: str,
    now: datetime,
    bars_1m: list[Bar],
    daily: list[Bar],
    volume_history: VolumeHistory,
) -> MarketContext:
    """The single builder for live scanning and the backtester, so neither can see the future.

    Drops every 1-minute bar after `now` and anything outside today's regular session, keeps only
    completed daily bars (today's only once the session has closed), and computes prior-day
    levels, VWAP, daily ATR and relative volume from what remains."""
    bars = _session_bars(bars_1m, now)
    done = _completed_daily(daily, now)
    today = now.astimezone(NY).date()
    before_today = [b for b in done if b.ts.astimezone(NY).date() < today]
    return MarketContext(
        symbol=symbol,
        now=now,
        bars_1m=bars,
        daily=done,
        prior=prior_day_levels(before_today),
        vwap=session_vwap(bars),
        rvol=_rvol(bars, now, volume_history),
        atr=atr(done, ATR_PERIOD),
        prior_rvol=_rvol(bars[:-1], now, volume_history),
    )


def _running_vwaps(bars: list[Bar]) -> list[Decimal | None]:
    return [session_vwap(bars[: i + 1]) for i in range(len(bars))]


# --- opening range breakout -------------------------------------------------------------


def _orb_passes(bars: list[Bar], vwap, rvol, rng, side: str) -> bool:
    """Does the last of `bars` close beyond the range, on the right side of VWAP, with volume?"""
    if not bars or vwap is None or rvol is None or rvol < ORB_MIN_RVOL:
        return False
    close = bars[-1].close
    high, low = rng
    return close > high and close > vwap if side == "long" else close < low and close < vwap


def _orb(ctx: MarketContext, side: str) -> Trigger | None:
    bars = _session_bars(ctx.bars_1m, ctx.now)
    rng = opening_range(bars, ORB_MINUTES)
    if rng is None:
        return None
    start = bars[0].ts.astimezone(NY).replace(hour=OPEN.hour, minute=OPEN.minute, second=0, microsecond=0)
    if bars[-1].ts < start + timedelta(minutes=ORB_MINUTES):
        return None  # the latest bar is still inside the range
    prior_vwap = session_vwap(bars[:-1])
    if not _orb_passes(bars, ctx.vwap, ctx.rvol, rng, side):
        return None
    if _orb_passes(bars[:-1], prior_vwap, ctx.prior_rvol, rng, side):
        return None  # the previous bar already broke out
    high, low = rng
    long = side == "long"
    return Trigger(
        setup=f"orb_{side}", style="intraday", side=side,
        level=high if long else low, stop_ref=(high + low) / 2,
        reasons=[
            f"Closed {'above' if long else 'below'} the 15-minute opening range",
            f"Relative volume {ctx.rvol:.1f}x, at least {ORB_MIN_RVOL}x",
            f"Price {'above' if long else 'below'} VWAP",
        ],
    )


def orb_long(ctx: MarketContext) -> Trigger | None:
    return _orb(ctx, "long")


def orb_short(ctx: MarketContext) -> Trigger | None:
    return _orb(ctx, "short")


# --- VWAP reclaim / loss ----------------------------------------------------------------


def _vwap_passes(bars: list[Bar], vwaps: list[Decimal | None], rvol, side: str) -> bool:
    """At least 3 of the last 10 bars closed on the other side of VWAP, then the last 2 closed across it."""
    if len(bars) < VWAP_CONFIRM_BARS or rvol is None or rvol < VWAP_MIN_RVOL:
        return False
    window = list(zip(bars, vwaps))[-VWAP_LOOKBACK:]
    if any(v is None for _, v in window):
        return False
    long = side == "long"
    across = lambda b, v: b.close > v if long else b.close < v  # noqa: E731
    other = lambda b, v: b.close < v if long else b.close > v  # noqa: E731
    if not all(across(b, v) for b, v in window[-VWAP_CONFIRM_BARS:]):
        return False
    return sum(1 for b, v in window if other(b, v)) >= VWAP_MIN_OTHER_SIDE


def _vwap_cross(ctx: MarketContext, side: str) -> Trigger | None:
    bars = _session_bars(ctx.bars_1m, ctx.now)
    if not bars or ctx.vwap is None:
        return None
    vwaps = _running_vwaps(bars)
    vwaps[-1] = ctx.vwap
    if not _vwap_passes(bars, vwaps, ctx.rvol, side):
        return None
    if _vwap_passes(bars[:-1], vwaps[:-1], ctx.prior_rvol, side):
        return None  # already confirmed on the previous bar
    long = side == "long"
    return Trigger(
        setup="vwap_reclaim_long" if long else "vwap_loss_short",
        style="intraday", side=side, level=ctx.vwap, stop_ref=ctx.vwap,
        reasons=[
            f"Spent at least {VWAP_MIN_OTHER_SIDE} of the last {VWAP_LOOKBACK} bars "
            f"{'below' if long else 'above'} VWAP",
            f"Two straight closes {'above' if long else 'below'} VWAP",
            f"Relative volume {ctx.rvol:.1f}x, at least {VWAP_MIN_RVOL}x",
        ],
    )


def vwap_reclaim_long(ctx: MarketContext) -> Trigger | None:
    return _vwap_cross(ctx, "long")


def vwap_loss_short(ctx: MarketContext) -> Trigger | None:
    return _vwap_cross(ctx, "short")


# --- daily base breakout / breakdown ----------------------------------------------------


def _base_passes(daily: list[Bar], side: str):
    """(base high, base low) if the last daily bar breaks out of a tight base of the 20 sessions
    before it, else None. Tightness is measured against the close of the last base session."""
    if len(daily) < BASE_SESSIONS + 1:
        return None
    base, bar = daily[-BASE_SESSIONS - 1 : -1], daily[-1]
    high, low = max(b.high for b in base), min(b.low for b in base)
    if high - low > BASE_MAX_WIDTH * base[-1].close:
        return None
    avg_volume = Decimal(sum(b.volume for b in base)) / BASE_SESSIONS
    if avg_volume <= 0 or bar.volume < BASE_MIN_VOLUME_MULT * avg_volume:
        return None
    beyond = bar.close > high if side == "long" else bar.close < low
    return (high, low) if beyond else None


def _base(ctx: MarketContext, side: str) -> Trigger | None:
    daily = _completed_daily(ctx.daily, ctx.now)
    # only on the nightly run, on today's completed bar
    if not daily or daily[-1].ts.astimezone(NY).date() != ctx.now.astimezone(NY).date():
        return None
    found = _base_passes(daily, side)
    if found is None or _base_passes(daily[:-1], side) is not None:
        return None
    high, low = found
    long = side == "long"
    return Trigger(
        setup="base_breakout_long" if long else "base_breakdown_short",
        style="swing", side=side, level=high if long else low, stop_ref=(high + low) / 2,
        reasons=[
            f"Closed {'above' if long else 'below'} a tight {BASE_SESSIONS}-session base",
            f"Base range within {BASE_MAX_WIDTH:.0%} of the close",
            f"Volume at least {BASE_MIN_VOLUME_MULT}x the {BASE_SESSIONS}-day average",
        ],
    )


def base_breakout_long(ctx: MarketContext) -> Trigger | None:
    return _base(ctx, "long")


def base_breakdown_short(ctx: MarketContext) -> Trigger | None:
    return _base(ctx, "short")


SETUPS: dict[str, Callable[[MarketContext], Trigger | None]] = {
    "orb_long": orb_long,
    "orb_short": orb_short,
    "vwap_reclaim_long": vwap_reclaim_long,
    "vwap_loss_short": vwap_loss_short,
    "base_breakout_long": base_breakout_long,
    "base_breakdown_short": base_breakdown_short,
}
