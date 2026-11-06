from datetime import datetime, timezone
from decimal import Decimal as D

from mytrader.engine.indicators import session_vwap, sma
from mytrader.models import Bar


def bar(price, vol, hh=15, mm=0, h=None, l=None):
    # 2026-11-05 is EST (UTC-5): 15:00 UTC = 10:00 ET
    ts = datetime(2026, 11, 5, hh, mm, tzinfo=timezone.utc)
    p = D(price)
    return Bar("SPY", ts, p, D(h) if h else p, D(l) if l else p, p, vol)


def test_vwap_weights_by_volume():
    assert session_vwap([bar(10, 100), bar(20, 300)]) == D("17.5")


def test_vwap_uses_typical_price():
    assert session_vwap([bar(10, 100, h=13, l=7)]) == D(10)
    assert session_vwap([bar(10, 100, h=14, l=8)]) == D(32) / 3


def test_vwap_ignores_extended_hours_bars():
    pre = bar(100, 1000, hh=13, mm=0)  # 8:00 ET
    post = bar(100, 1000, hh=21, mm=30)  # 16:30 ET
    assert session_vwap([pre, bar(10, 100), post]) == D(10)
    assert session_vwap([bar(10, 100, hh=14, mm=30)]) == D(10)  # 9:30 ET counts
    assert session_vwap([bar(10, 100, hh=21, mm=0)]) is None  # 16:00 ET excluded


def test_vwap_none_without_bars_or_volume():
    assert session_vwap([]) is None
    assert session_vwap([bar(10, 0)]) is None
    assert session_vwap([pre := bar(10, 100, hh=13)]) is None


def test_sma_needs_enough_data():
    assert sma([D("1")] * 19, 20) is None


def test_sma_uses_last_n():
    assert sma([D(100)] + [D(i) for i in range(1, 21)], 20) == D("10.5")
