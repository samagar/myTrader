"""Pure indicator maths for the market regime."""
from datetime import datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from mytrader.models import Bar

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
