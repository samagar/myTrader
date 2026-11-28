from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.engine.indicators import (
    DayLevels,
    atr,
    ema,
    opening_range,
    prior_day_levels,
    relative_volume,
    rsi,
    session_vwap,
    sma,
)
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


def hlc(h, l, c, ts=None):
    ts = ts or datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
    return Bar("SPY", ts, D(c), D(h), D(l), D(c), 100)


def bars_for_minutes(n, start=datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc), skip=()):
    """One bar per minute from `start` (9:30 ET on 2026-11-05, EST); high 101, low 99."""
    return [
        Bar("SPY", start + timedelta(minutes=i), D(100), D(101), D(99), D(100), 10)
        for i in range(n)
        if i not in skip
    ]


def test_ema_seeds_with_sma_and_weights_recent():
    assert ema([D(1), D(2), D(3)], 2)[-1] == D("2.5")


def test_ema_starts_at_the_seed_and_needs_n_closes():
    assert ema([D(1), D(2), D(3)], 2)[0] == D("1.5")
    assert ema([D(1)], 2) == []
    assert ema([D(1)], 0) == []


def test_rsi_all_gains_is_100():
    assert rsi([D(i) for i in range(1, 17)]) == D("100")


def test_rsi_all_losses_is_0():
    assert rsi([D(i) for i in range(20, 4, -1)]) == D("0")


def test_rsi_too_short_is_none():
    assert rsi([D(1)] * 14) is None


def test_rsi_flat_is_none():
    assert rsi([D(5)] * 20) is None


def test_rsi_uses_wilder_smoothing():
    # n=2: first change +1 and -1 seed avg gain 0.5 / avg loss 0.5; next change +2 smooths to
    # gain (0.5*1+2)/2 = 1.25, loss (0.5*1+0)/2 = 0.25 -> RS 5 -> RSI 100 - 100/6
    closes = [D(10), D(11), D(10), D(12)]
    assert rsi(closes, 2) == D(100) - D(100) / 6


def test_atr_uses_true_range_across_gaps():
    assert atr([hlc(10, 9, 10), hlc(12, 11, 12)], 1) == D("2")


def test_atr_wilder_smoothing_and_seed():
    bars = [hlc(10, 9, 10), hlc(11, 9, 10), hlc(13, 12, 13)]
    # TRs: 1, 2, 3 ; seed over first 2 = 1.5 ; then (1.5*1 + 3) / 2
    assert atr(bars, 2) == D("2.25")


def test_atr_too_short_is_none():
    assert atr([hlc(10, 9, 10)], 2) is None
    assert atr([], 1) is None
    assert atr([hlc(10, 9, 10)], 0) is None


def test_relative_volume_compares_same_minute():
    assert relative_volume(300, [100, 100]) == D("3")


def test_relative_volume_no_history_is_none():
    assert relative_volume(300, []) is None


def test_relative_volume_zero_average_is_none():
    assert relative_volume(300, [0, 0]) is None


def test_opening_range_needs_the_full_window():
    assert opening_range(bars_for_minutes(14)) is None


def test_opening_range_high_low():
    assert opening_range(bars_for_minutes(15)) == (D("101"), D("99"))


def test_opening_range_empty_is_none():
    assert opening_range([]) is None


def test_opening_range_ignores_premarket_and_later_bars():
    pre = Bar("SPY", datetime(2026, 11, 5, 14, 29, tzinfo=timezone.utc), D(100), D(150), D(50), D(100), 10)
    after = Bar("SPY", datetime(2026, 11, 5, 14, 45, tzinfo=timezone.utc), D(100), D(200), D(1), D(100), 10)
    assert opening_range([pre] + bars_for_minutes(15) + [after]) == (D("101"), D("99"))


def test_opening_range_tolerates_a_missing_minute_if_the_15th_is_reached():
    assert opening_range(bars_for_minutes(15, skip=(5,))) == (D("101"), D("99"))


def test_opening_range_incomplete_when_the_last_minute_is_missing():
    assert opening_range(bars_for_minutes(15, skip=(14,))) is None


def test_opening_range_follows_dst():
    # 2026-07-01 is EDT: 9:30 ET = 13:30 UTC
    edt = bars_for_minutes(15, start=datetime(2026, 7, 1, 13, 30, tzinfo=timezone.utc))
    assert opening_range(edt) == (D("101"), D("99"))
    # the same UTC clock as a winter open is 8:30 ET in summer: not the open
    assert opening_range(bars_for_minutes(15, start=datetime(2026, 7, 1, 14, 30, tzinfo=timezone.utc))) is None


def test_opening_range_on_a_half_day():
    # 2026-11-27 (day after Thanksgiving) closes at 13:00 but opens at 9:30 ET = 14:30 UTC
    half = bars_for_minutes(15, start=datetime(2026, 11, 27, 14, 30, tzinfo=timezone.utc))
    assert opening_range(half) == (D("101"), D("99"))


def test_opening_range_none_on_a_closed_day():
    sat = bars_for_minutes(15, start=datetime(2026, 11, 7, 14, 30, tzinfo=timezone.utc))
    assert opening_range(sat) is None


def test_opening_range_custom_window():
    assert opening_range(bars_for_minutes(5), minutes=5) == (D("101"), D("99"))
    assert opening_range(bars_for_minutes(4), minutes=5) is None


def test_prior_day_levels_takes_the_latest_daily_bar():
    d1 = Bar("SPY", datetime(2026, 11, 3, 21, tzinfo=timezone.utc), D(1), D(5), D(0), D(2), 1)
    d2 = Bar("SPY", datetime(2026, 11, 4, 21, tzinfo=timezone.utc), D(1), D(7), D(3), D(4), 1)
    assert prior_day_levels([d1, d2]) == DayLevels(D(7), D(3), D(4))


def test_prior_day_levels_empty_is_none():
    assert prior_day_levels([]) is None


def test_opening_range_none_when_the_first_bars_are_missing():
    assert opening_range(bars_for_minutes(15, skip=(0, 1, 2))) is None
    assert opening_range(bars_for_minutes(15)[14:]) is None  # a lone 9:44 bar


def test_opening_range_tolerates_a_missing_first_bar():
    assert opening_range(bars_for_minutes(15, skip=(0,))) == (D("101"), D("99"))
    assert opening_range(bars_for_minutes(15, skip=(0, 1))) == (D("101"), D("99"))
