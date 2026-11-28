"""Sample signals for demo mode. Made-up numbers; nothing here reaches a real account."""
from datetime import datetime, timedelta
from decimal import Decimal

from mytrader.engine.risk import RiskPlan
from mytrader.engine.score import Check, Scored
from mytrader.engine.setups import Trigger
from mytrader.engine.signals import Signal, SignalStore
from mytrader.models import Bar

D = Decimal
DEMO_IN_PLAY = [
    {"symbol": "SMCI", "change_pct": "5.2", "rvol": "4.2"},
    {"symbol": "PLTR", "change_pct": "3.4", "rvol": "2.8"},
    {"symbol": "NVDA", "change_pct": "2.3", "rvol": "3.1"},
    {"symbol": "AMD", "change_pct": "2.1", "rvol": "1.9"},
    {"symbol": "XOM", "change_pct": "-1.9", "rvol": "1.4"},
    {"symbol": "CVS", "change_pct": "-4.6", "rvol": "3.6"},
]
BORROW = "Confirm you can borrow before entering"
TRADABLE = "Confirm it's tradable in Robinhood"


def seed_demo_signals(store: SignalStore, now: datetime, paper: bool) -> None:
    samples = [
        ("NVDA", "orb_long", "intraday", "long", "142.10", "142.60", "141.40", "145.452", "2.4", 211, 86,
         ["Closed above the 15-minute opening range", "Relative volume 3.1x, at least 1.5x", "Price above VWAP"],
         [TRADABLE], ("agree", "A clean break on real volume with the market behind it.")),
        ("AMD", "base_breakout_long", "swing", "long", "168.00", "169.00", "164.50", "178.50", "2.1", 56, 81,
         ["Closed above a tight 20-session base", "Base range within 8% of the close"],
         [TRADABLE], ("caution", "The base is tight, but it needs a close above 168 to confirm.")),
        ("RIVN", "vwap_loss_short", "intraday", "short", "13.42", "13.50", "13.62", "13.02", "2", 1266, 74,
         ["Two straight closes below VWAP", "Relative volume 1.6x, at least 1.2x"],
         [TRADABLE, BORROW], None),
    ]
    for symbol, setup, style, side, low, high, stop, target, rr, shares, score, reasons, warnings, opinion in samples:
        far = D(target) + (D(high) - D(target)) * D("0.9")
        trigger = Trigger(setup, style, side, D(low if side == "long" else high), D(stop), reasons)
        plan = RiskPlan(D(low), D(high), D(stop), D(target), D(rr), shares, D("253"),
                        now + timedelta(hours=6), far, warnings)
        checklist = [Check(True, r) for r in reasons] + [Check(False, w) for w in warnings if w == BORROW]
        signal = store.add(symbol, trigger, plan, Scored(score, checklist), paper)
        if signal is not None and opinion is not None:
            store.set_opinion(signal.id, *opinion)


def demo_bars(signal: Signal, now: datetime) -> list[Bar]:
    """A made-up climb to the entry zone, for the chart."""
    step = timedelta(days=1) if signal.style == "swing" else timedelta(minutes=1)
    entry = (signal.entry_low + signal.entry_high) / 2
    span = abs(signal.target - signal.stop)
    sign = 1 if signal.side == "long" else -1
    bars, price = [], entry - sign * span / 3
    count = 60
    for i in range(count):
        wiggle = span * D(((i * 37) % 11) - 5) / 120
        close = entry - sign * span / 3 * (count - 1 - i) / (count - 1) + wiggle
        high, low = max(price, close) + span / 60, min(price, close) - span / 60
        bars.append(Bar(signal.symbol, now - step * (count - i), price, high, low, close, 1000 + 40 * i))
        price = close
    return bars
