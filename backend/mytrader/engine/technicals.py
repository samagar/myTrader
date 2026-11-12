"""Daily-chart technical analysis for one stock: every reading says what it shows and which
way it leans, so the screen can list the evidence behind a call. Uses completed days only."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from mytrader.models import Bar

BULL, BEAR, NEUTRAL = "bull", "bear", "neutral"
MIN_BARS = 30


@dataclass(frozen=True)
class Reading:
    name: str
    value: str
    stance: str  # bull | bear | neutral
    note: str


@dataclass(frozen=True)
class Technicals:
    symbol: str
    as_of: str
    close: Decimal
    change_pct: Decimal
    tilt: Decimal  # -1 (all bearish) .. +1 (all bullish)
    atr_pct: Decimal  # typical daily range as % of price
    two_pct_days: Decimal  # % of the last 60 sessions with a 2%+ high-low range
    support: Decimal  # lowest low of the last 20 sessions
    resistance: Decimal  # highest high of the last 20 sessions
    readings: list[Reading]
    rel_volume: Decimal = Decimal(1)  # last session's volume vs its 20-session average
    rsi: Decimal | None = None
    dollar_volume: Decimal = Decimal(0)  # 20-session average of price x shares


def _d(x: float, places: int = 2) -> Decimal:
    return Decimal(str(round(x, places)))


def _sma(v: list[float], n: int) -> float | None:
    return sum(v[-n:]) / n if len(v) >= n else None


def _ema(v: list[float], n: int) -> list[float]:
    if len(v) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(v[:n]) / n]
    for x in v[n:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def _rsi(v: list[float], n: int = 14) -> float | None:
    if len(v) < n + 1:
        return None
    ch = [b - a for a, b in zip(v, v[1:])]
    gain = sum(max(c, 0) for c in ch[:n]) / n
    loss = sum(max(-c, 0) for c in ch[:n]) / n
    for c in ch[n:]:
        gain = (gain * (n - 1) + max(c, 0)) / n
        loss = (loss * (n - 1) + max(-c, 0)) / n
    return 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)


def analyze(symbol: str, bars: list[Bar]) -> Technicals | None:
    """None when there are fewer than 30 completed daily bars."""
    bars = sorted(bars, key=lambda b: b.ts)
    if len(bars) < MIN_BARS:
        return None
    c = [float(b.close) for b in bars]
    h = [float(b.high) for b in bars]
    lo = [float(b.low) for b in bars]
    vol = [float(b.volume) for b in bars]
    last = c[-1]
    out: list[Reading] = []

    def add(name: str, value: str, stance: str, note: str) -> None:
        out.append(Reading(name, value, stance, note))

    # trend: moving averages
    s20, s50, s200 = _sma(c, 20), _sma(c, 50), _sma(c, 200)
    if s50:
        gap = (last / s50 - 1) * 100
        add("50-day average", f"${s50:.2f} ({gap:+.1f}%)", BULL if last > s50 else BEAR,
            "Price is above its 50-day average: the medium-term trend is up." if last > s50
            else "Price is below its 50-day average: the medium-term trend is down.")
    if s200:
        gap = (last / s200 - 1) * 100
        add("200-day average", f"${s200:.2f} ({gap:+.1f}%)", BULL if last > s200 else BEAR,
            "Above the 200-day line: long-term uptrend." if last > s200 else "Below the 200-day line: long-term downtrend.")
    if s20 and s50:
        add("20 vs 50-day", f"{s20:.2f} vs {s50:.2f}", BULL if s20 > s50 else BEAR,
            "The short-term average is above the medium-term one: momentum is positive." if s20 > s50
            else "The short-term average is below the medium-term one: momentum is negative.")

    # momentum: RSI
    r = _rsi(c)
    if r is not None:
        if r >= 70:
            add("RSI (14)", f"{r:.0f}", BEAR, "Overbought: strong run, but a pullback is more likely. Be careful buying here.")
        elif r <= 30:
            add("RSI (14)", f"{r:.0f}", BULL, "Oversold: sold hard, a bounce is more likely. Be careful shorting here.")
        elif r >= 55:
            add("RSI (14)", f"{r:.0f}", BULL, "Buyers are in control, with room before overbought.")
        elif r <= 45:
            add("RSI (14)", f"{r:.0f}", BEAR, "Sellers are in control, with room before oversold.")
        else:
            add("RSI (14)", f"{r:.0f}", NEUTRAL, "Neutral momentum.")

    # momentum: MACD
    e12, e26 = _ema(c, 12), _ema(c, 26)
    if e12 and e26:
        macd = [a - b for a, b in zip(e12[len(e12) - len(e26):], e26)]
        sig = _ema(macd, 9)
        if sig:
            hist = macd[-1] - sig[-1]
            prev = macd[-2] - sig[-2] if len(sig) > 1 else hist
            rising = hist > prev
            stance = BULL if hist > 0 else BEAR
            note = ("MACD is above its signal line" if hist > 0 else "MACD is below its signal line") + (
                " and strengthening." if (hist > 0) == rising else " but fading.")
            add("MACD (12,26,9)", f"{hist:+.2f}", stance, note)

    # volatility: Bollinger bands
    if len(c) >= 20:
        w = c[-20:]
        mid = sum(w) / 20
        sd = (sum((x - mid) ** 2 for x in w) / 20) ** 0.5
        up, dn = mid + 2 * sd, mid - 2 * sd
        pb = (last - dn) / (up - dn) if up > dn else 0.5
        width = (up - dn) / mid * 100 if mid else 0
        if last > up:
            add("Bollinger (20,2)", f"%B {pb:.2f}", BEAR, "Closed above the upper band: stretched, pullback risk (or a strong breakout).")
        elif last < dn:
            add("Bollinger (20,2)", f"%B {pb:.2f}", BULL, "Closed below the lower band: stretched down, bounce risk (or a breakdown).")
        elif pb >= 0.8:
            add("Bollinger (20,2)", f"%B {pb:.2f}", BULL, "Riding the upper band: strong, but nearing a stretch.")
        elif pb <= 0.2:
            add("Bollinger (20,2)", f"%B {pb:.2f}", BEAR, "Hugging the lower band: weak.")
        else:
            add("Bollinger (20,2)", f"%B {pb:.2f}", NEUTRAL, "Inside the bands, no stretch.")
        widths = []
        for i in range(max(20, len(c) - 60), len(c) + 1):
            x = c[i - 20:i]
            m = sum(x) / 20
            s = (sum((y - m) ** 2 for y in x) / 20) ** 0.5
            widths.append(4 * s / m if m else 0)
        if widths and width / 100 <= min(widths) * 1.05:
            add("Band squeeze", f"{width:.1f}% wide", NEUTRAL, "The tightest range in 60 days: a big move often follows. Direction unknown until it breaks.")

    # volume
    rel_vol = 1.0
    if len(vol) >= 21 and sum(vol[-21:-1]):
        rel_vol = vol[-1] / (sum(vol[-21:-1]) / 20)
    if len(vol) >= 21 and sum(vol[-21:-1]):
        ratio = vol[-1] / (sum(vol[-21:-1]) / 20)
        up_day = c[-1] >= c[-2]
        if ratio >= 1.5:
            add("Volume", f"{ratio:.1f}x average", BULL if up_day else BEAR,
                "Heavy buying on the last session." if up_day else "Heavy selling on the last session.")
        else:
            add("Volume", f"{ratio:.1f}x average", NEUTRAL, "Ordinary volume.")

    # position in range
    hi20, lo20 = max(h[-20:]), min(lo[-20:])
    if last >= hi20 * 0.995:
        add("20-day range", f"${lo20:.2f}–${hi20:.2f}", BULL, "At the top of its 20-day range: a breakout if it holds.")
    elif last <= lo20 * 1.005:
        add("20-day range", f"${lo20:.2f}–${hi20:.2f}", BEAR, "At the bottom of its 20-day range: a breakdown if it holds.")
    else:
        add("20-day range", f"${lo20:.2f}–${hi20:.2f}", NEUTRAL, "Mid-range.")

    # how far it usually moves
    ranges = [(h[i] - lo[i]) / c[i - 1] * 100 for i in range(max(1, len(c) - 60), len(c))]
    tr = [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(max(1, len(c) - 14), len(c))]
    atr_pct = sum(tr) / len(tr) / last * 100
    two = sum(1 for x in ranges if x >= 2) / len(ranges) * 100
    add("Typical move", f"{atr_pct:.1f}% a day", BULL if atr_pct >= 2 else NEUTRAL,
        f"Moved 2%+ (high to low) on {two:.0f}% of the last 60 sessions.")

    leaning = [x for x in out if x.stance != NEUTRAL]
    scored = [x for x in out if x.name != "Typical move"]
    bulls = sum(1 for x in scored if x.stance == BULL)
    bears = sum(1 for x in scored if x.stance == BEAR)
    tilt = (bulls - bears) / len(scored) if scored else 0.0
    change = (last / c[-2] - 1) * 100 if len(c) > 1 else 0.0
    return Technicals(
        symbol=symbol, as_of=bars[-1].ts.date().isoformat(), close=_d(last), change_pct=_d(change),
        tilt=_d(tilt), atr_pct=_d(atr_pct), two_pct_days=_d(two, 0), support=_d(lo20), resistance=_d(hi20),
        readings=out if leaning or out else out, rel_volume=_d(rel_vol), rsi=_d(r, 0) if r is not None else None,
        dollar_volume=_d(sum(a * b for a, b in zip(c[-20:], vol[-20:])) / 20, 0),
    )
