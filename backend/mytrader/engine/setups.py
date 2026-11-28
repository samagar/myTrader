"""Launch trading setups: pure functions of a MarketContext, plus the one context builder.

A setup never keeps state. A trigger is only ever the first bar today that satisfies its rule, and
only while that bar is fresh, so live and backtest agree on one per symbol, setup and session."""
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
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
SESSION_MINUTES = 390
MINUTE = timedelta(minutes=1)
FRESH = timedelta(minutes=2)  # the last visible bar may be at most this old

# Prior sessions' cumulative volume by minute, from the SAME feed as the 1-minute bars (IEX with
# IEX, SIP with SIP; mixing feeds makes rvol meaningless). Outer key: the session date. Inner key:
# minutes since the 9:30 open (0 is the 9:30 bar). Value: shares traded from the open through the
# end of that minute bar. A session missing the needed minute is skipped, never guessed.
VolumeHistory = Mapping[date, Mapping[int, int]]


@dataclass(frozen=True)
class MarketContext:
    """Everything a setup may look at. `vwaps` and `rvols` hold one value per bar of `bars_1m`
    (same order), each computed from the bars up to and including that bar; `vwap` and `rvol` are
    the latest of those, kept for display. Setups read the per-bar lists, so they can ask whether
    an earlier bar already satisfied a rule."""

    symbol: str
    now: datetime
    bars_1m: list[Bar]  # today's regular-session bars
    daily: list[Bar]  # completed daily bars, oldest first
    prior: DayLevels | None  # high/low/close of the last session before today
    vwap: Decimal | None
    rvol: Decimal | None  # None with too little history
    atr: Decimal | None  # daily ATR(14)
    vwaps: list[Decimal | None] = field(default_factory=list)
    rvols: list[Decimal | None] = field(default_factory=list)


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


def _visible_indices(bars: list[Bar], now: datetime) -> list[int]:
    """Indices of today's (New York) regular-session bars that are finished at `now`.

    Bars are stamped with the minute's start, so a bar is finished once ts + 1 minute <= now; the
    bar stamped `now` is still open and invisible. On a half day nothing at or after the early
    close counts."""
    today = now.astimezone(NY).date()
    end = session_close(today)
    if end is None:
        return []
    keep = []
    for i, b in enumerate(bars):
        t = b.ts.astimezone(NY)
        if (b.ts + MINUTE <= now and t.date() == today and OPEN <= t.time() < CLOSE
                and b.ts < end):
            keep.append(i)
    return sorted(keep, key=lambda i: bars[i].ts)


def cumulative_vwaps(bars: list[Bar]) -> list[Decimal | None]:
    """Session VWAP after each bar, in one pass (same maths as session_vwap)."""
    num, vol, out = Decimal(0), 0, []
    for b in bars:
        if b.volume > 0:
            num += (b.high + b.low + b.close) / 3 * b.volume
            vol += b.volume
        out.append(num / vol if vol else None)
    return out


def cumulative_rvols(bars: list[Bar], today: date, history: VolumeHistory) -> list[Decimal | None]:
    """Relative volume after each bar against sessions before `today`, in one pass."""
    days = sorted((d for d in history if d < today), reverse=True)[:RVOL_MAX_SESSIONS]
    out, cum = [], 0
    for b in bars:
        cum += b.volume
        minute = _minute_offset(b.ts)
        same_minute = [history[d][minute] for d in days if minute in history[d]]
        out.append(relative_volume(cum, same_minute) if len(same_minute) >= RVOL_MIN_SESSIONS else None)
    return out


def _view(ctx: MarketContext):
    """(bars, vwaps, rvols) of the visible bars, or None when the lists don't line up."""
    n = len(ctx.bars_1m)
    if len(ctx.vwaps) != n or len(ctx.rvols) != n:
        return None
    idx = _visible_indices(ctx.bars_1m, ctx.now)
    if not idx:
        return None
    return ([ctx.bars_1m[i] for i in idx], [ctx.vwaps[i] for i in idx], [ctx.rvols[i] for i in idx])


def _fresh(ctx: MarketContext, bars: list[Bar], hit: int | None) -> bool:
    """Did today's first satisfying bar end within the fresh window? Only the first bar counts,
    and a slightly late or skipped scan still finds it; the store refuses a repeat."""
    return hit is not None and ctx.now - (bars[hit].ts + MINUTE) <= FRESH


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


def build_context(
    symbol: str,
    now: datetime,
    bars_1m: list[Bar],
    daily: list[Bar],
    volume_history: VolumeHistory,
) -> MarketContext:
    """The single builder for live scanning and the backtester, so neither can see the future.

    The `now` contract: 1-minute bars are stamped with the minute's start, so a bar is only known
    once its minute has ended. Pass `now` as the time the decision is made: live, the current
    clock; in a replay, the END time of the latest bar being replayed (bar ts + 1 minute). A bar
    stamped `now` is still open and is dropped. Daily-bar setups need `now` at or after the
    session close, when today's daily bar is complete.

    Drops every 1-minute bar not yet finished at `now`, anything outside today's regular session
    (bounded by the early close on half days), and any daily bar not completed (today's only once
    the session has closed). Prior-day levels, daily ATR and the per-bar VWAP and relative volume
    are computed from what remains, in one cumulative pass."""
    all_bars = list(bars_1m)
    bars = [all_bars[i] for i in _visible_indices(all_bars, now)]
    done = _completed_daily(daily, now)
    today = now.astimezone(NY).date()
    before_today = [b for b in done if b.ts.astimezone(NY).date() < today]
    vwaps = cumulative_vwaps(bars)
    rvols = cumulative_rvols(bars, today, volume_history)
    return MarketContext(
        symbol=symbol,
        now=now,
        bars_1m=bars,
        daily=done,
        prior=prior_day_levels(before_today),
        vwap=vwaps[-1] if vwaps else None,
        rvol=rvols[-1] if rvols else None,
        atr=atr(done, ATR_PERIOD),
        vwaps=vwaps,
        rvols=rvols,
    )


def session_volume_curve(bars: list[Bar]) -> dict[int, int]:
    """One session's VolumeHistory entry: cumulative volume at every minute of a full session,
    carried across minutes with no bar, so a quiet minute doesn't drop out of the comparison."""
    by_minute: dict[int, int] = {}
    for b in bars:
        minute = _minute_offset(b.ts)
        by_minute[minute] = by_minute.get(minute, 0) + b.volume
    curve, total = {}, 0
    for minute in range(SESSION_MINUTES):
        total += by_minute.get(minute, 0)
        curve[minute] = total
    return curve


# --- opening range breakout -------------------------------------------------------------


def _orb_ok(bar: Bar, vwap, rvol, rng, side: str, start: datetime) -> bool:
    """Is this bar past the 15-minute range, beyond it, on the right side of VWAP, on volume?"""
    if bar.ts < start + timedelta(minutes=ORB_MINUTES) or vwap is None:
        return False
    if rvol is None or rvol < ORB_MIN_RVOL:
        return False
    high, low = rng
    return bar.close > high and bar.close > vwap if side == "long" else bar.close < low and bar.close < vwap


def _orb(ctx: MarketContext, side: str) -> Trigger | None:
    view = _view(ctx)
    if view is None:
        return None
    bars, vwaps, rvols = view
    rng = opening_range(bars, ORB_MINUTES)
    if rng is None:
        return None
    start = bars[0].ts.astimezone(NY).replace(hour=OPEN.hour, minute=OPEN.minute, second=0, microsecond=0)
    hit = next((i for i, (b, v, r) in enumerate(zip(bars, vwaps, rvols))
                if _orb_ok(b, v, r, rng, side, start)), None)
    if not _fresh(ctx, bars, hit):
        return None
    high, low = rng
    long = side == "long"
    return Trigger(
        setup=f"orb_{side}", style="intraday", side=side,
        level=high if long else low, stop_ref=(high + low) / 2,
        reasons=[
            f"Closed {'above' if long else 'below'} the 15-minute opening range",
            f"Relative volume {rvols[hit]:.1f}x, at least {ORB_MIN_RVOL}x",
            f"Price {'above' if long else 'below'} VWAP",
        ],
    )


def orb_long(ctx: MarketContext) -> Trigger | None:
    return _orb(ctx, "long")


def orb_short(ctx: MarketContext) -> Trigger | None:
    return _orb(ctx, "short")


# --- VWAP reclaim / loss ----------------------------------------------------------------


def _vwap_ok(bars: list[Bar], vwaps, rvols, i: int, side: str) -> bool:
    """Bars i-1 and i closed across VWAP, and at least 3 of the up-to-10 bars before them closed
    on the other side, with rvol at bar i of at least 1.2."""
    if i < VWAP_CONFIRM_BARS or rvols[i] is None or rvols[i] < VWAP_MIN_RVOL:
        return False
    long = side == "long"
    confirm = range(i - VWAP_CONFIRM_BARS + 1, i + 1)
    if any(vwaps[k] is None for k in confirm):
        return False
    if not all((bars[k].close > vwaps[k]) if long else (bars[k].close < vwaps[k]) for k in confirm):
        return False
    first = i - VWAP_CONFIRM_BARS
    before = range(max(0, first - VWAP_LOOKBACK + 1), first + 1)
    other = sum(
        1 for k in before
        if vwaps[k] is not None and ((bars[k].close < vwaps[k]) if long else (bars[k].close > vwaps[k]))
    )
    return other >= VWAP_MIN_OTHER_SIDE


def _vwap_cross(ctx: MarketContext, side: str) -> Trigger | None:
    view = _view(ctx)
    if view is None:
        return None
    bars, vwaps, rvols = view
    hit = next((i for i in range(len(bars)) if _vwap_ok(bars, vwaps, rvols, i, side)), None)
    if not _fresh(ctx, bars, hit):
        return None
    long = side == "long"
    return Trigger(
        setup="vwap_reclaim_long" if long else "vwap_loss_short",
        style="intraday", side=side, level=vwaps[hit], stop_ref=vwaps[hit],
        reasons=[
            f"Spent at least {VWAP_MIN_OTHER_SIDE} of the prior {VWAP_LOOKBACK} bars "
            f"{'below' if long else 'above'} VWAP",
            f"Two straight closes {'above' if long else 'below'} VWAP",
            f"Relative volume {rvols[hit]:.1f}x, at least {VWAP_MIN_RVOL}x",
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


def first_trigger_bar(setup: str, ctx: MarketContext) -> int | None:
    """Index in ctx.bars_1m of the first bar satisfying an intraday setup's rule, for a whole
    session at once. A backtest shortcut: the caller still confirms through SETUPS at that bar."""
    side = "long" if setup.endswith("long") else "short"
    bars, vwaps, rvols = ctx.bars_1m, ctx.vwaps, ctx.rvols
    if not bars:
        return None
    if setup.startswith("orb"):
        rng = opening_range(bars, ORB_MINUTES)
        if rng is None:
            return None
        start = bars[0].ts.astimezone(NY).replace(hour=OPEN.hour, minute=OPEN.minute, second=0, microsecond=0)
        hits = (i for i in range(len(bars)) if _orb_ok(bars[i], vwaps[i], rvols[i], rng, side, start))
    else:
        hits = (i for i in range(len(bars)) if _vwap_ok(bars, vwaps, rvols, i, side))
    return next(hits, None)


def base_candidate(daily: list[Bar], side: str) -> bool:
    """Does the last daily bar break a tight base? A cheap pre-check for the backtester."""
    return _base_passes(daily, side) is not None


SETUPS: dict[str, Callable[[MarketContext], Trigger | None]] = {
    "orb_long": orb_long,
    "orb_short": orb_short,
    "vwap_reclaim_long": vwap_reclaim_long,
    "vwap_loss_short": vwap_loss_short,
    "base_breakout_long": base_breakout_long,
    "base_breakdown_short": base_breakdown_short,
}
