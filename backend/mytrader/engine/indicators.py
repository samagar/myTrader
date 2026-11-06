"""Pure indicator maths for the market regime."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from mytrader.models import Bar
from mytrader.portfolio.calendar import xnys

NY = ZoneInfo("America/New_York")
OPEN, CLOSE = time(9, 30), time(16, 0)


def session_vwap(bars: list[Bar]) -> Decimal | None:
    """Volume-weighted typical price (high+low+close)/3 of regular-session bars (9:30-16:00 ET).

    None when there are no such bars or their total volume is zero."""
    num, vol = Decimal(0), 0
    for b in bars:
        t = b.ts.astimezone(NY).time()
        if not (OPEN <= t < CLOSE) or b.volume <= 0:
            continue
        num += (b.high + b.low + b.close) / 3 * b.volume
        vol += b.volume
    return num / vol if vol else None


def sma(closes: list[Decimal], n: int) -> Decimal | None:
    """Mean of the last n closes, or None when fewer than n are known."""
    if n <= 0 or len(closes) < n:
        return None
    return sum(closes[-n:], Decimal(0)) / n


@dataclass(frozen=True)
class DayLevels:
    high: Decimal
    low: Decimal
    close: Decimal


def ema(closes: list[Decimal], n: int) -> list[Decimal]:
    """Exponential moving average, seeded with the SMA of the first n closes.

    One value per close from the n-th on, so the last item is the current EMA; empty when
    fewer than n closes are known."""
    if n <= 0 or len(closes) < n:
        return []
    k = Decimal(2) / (n + 1)
    value = sum(closes[:n], Decimal(0)) / n
    out = [value]
    for c in closes[n:]:
        value = c * k + value * (1 - k)
        out.append(value)
    return out


def rsi(closes: list[Decimal], n: int = 14) -> Decimal | None:
    """Wilder's RSI over closes; needs n+1 closes. 100 when nothing fell, None when flat."""
    if n <= 0 or len(closes) < n + 1:
        return None
    changes = [b - a for a, b in zip(closes, closes[1:])]
    gain = sum((max(c, Decimal(0)) for c in changes[:n]), Decimal(0)) / n
    loss = sum((max(-c, Decimal(0)) for c in changes[:n]), Decimal(0)) / n
    for c in changes[n:]:
        gain = (gain * (n - 1) + max(c, Decimal(0))) / n
        loss = (loss * (n - 1) + max(-c, Decimal(0))) / n
    if loss == 0:
        return Decimal(100) if gain > 0 else None
    return Decimal(100) - Decimal(100) / (1 + gain / loss)


def atr(bars: list[Bar], n: int = 14) -> Decimal | None:
    """Wilder's average true range; None when fewer than n bars are known.

    True range spans the gap from the previous close; the first bar has only high-low."""
    if n <= 0 or len(bars) < n:
        return None
    trs = []
    for i, b in enumerate(bars):
        tr = b.high - b.low
        if i:
            prev = bars[i - 1].close
            tr = max(tr, abs(b.high - prev), abs(b.low - prev))
        trs.append(tr)
    value = sum(trs[:n], Decimal(0)) / n
    for tr in trs[n:]:
        value = (value * (n - 1) + tr) / n
    return value


def relative_volume(today_cum: int, history_same_minute: list[int]) -> Decimal | None:
    """Today's cumulative volume over the average cumulative volume at the same minute on
    earlier days; None with no history or an average of zero."""
    if not history_same_minute:
        return None
    avg = Decimal(sum(history_same_minute)) / len(history_same_minute)
    return Decimal(today_cum) / avg if avg else None


def opening_range(bars: list[Bar], minutes: int = 15) -> tuple[Decimal, Decimal] | None:
    """(high, low) of the first `minutes` minutes after the XNYS open of the latest bar's session.

    The open comes from the exchange calendar, so half days and DST are right. A missing
    minute is tolerated, but the window only counts as complete once a bar lands within 2 minutes
    of the open and another reaches its last minute; otherwise (or on a closed day) None."""
    if minutes <= 0 or not bars:
        return None
    day = max(b.ts for b in bars).astimezone(NY).date().isoformat()
    if not xnys().is_session(day):
        return None
    start = xnys().session_open(day).to_pydatetime()
    end = start + timedelta(minutes=minutes)
    window = [b for b in bars if start <= b.ts < end]
    if not window:
        return None
    # both ends must be near the edges, else the range would silently cover a partial window
    if min(b.ts for b in window) > start + timedelta(minutes=2):
        return None
    if max(b.ts for b in window) < end - timedelta(minutes=1):
        return None
    return max(b.high for b in window), min(b.low for b in window)


def prior_day_levels(daily: list[Bar]) -> DayLevels | None:
    """High, low and close of the most recent daily bar (callers pass completed days only)."""
    if not daily:
        return None
    last = max(daily, key=lambda b: b.ts)
    return DayLevels(last.high, last.low, last.close)
