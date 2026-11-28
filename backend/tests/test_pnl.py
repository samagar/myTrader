from decimal import Decimal as D

from mytrader.portfolio.pnl import position_day_pnl


def test_long_held_overnight():
    assert position_day_pnl(D("10"), D("10"), D("105"), D("100"), D("90")) == D("50")


def test_short_gains_when_price_falls():
    assert position_day_pnl(D("-10"), D("-10"), D("95"), D("100"), D("120")) == D("50")


def test_short_loses_when_price_rises():
    assert position_day_pnl(D("-10"), D("-10"), D("105"), D("100"), D("120")) == D("-50")


def test_opened_today_uses_cost():
    assert position_day_pnl(D("10"), D("0"), D("105"), D("100"), D("102")) == D("30")


def test_added_to_position_splits_basis():
    assert position_day_pnl(D("15"), D("10"), D("105"), D("100"), D("104")) == D("55")


def test_added_to_short_splits_basis():
    assert position_day_pnl(D("-15"), D("-10"), D("95"), D("100"), D("96")) == D("55")


def test_trimmed_position_only_counts_shares_still_held():
    assert position_day_pnl(D("4"), D("10"), D("105"), D("100"), D("90")) == D("20")


def test_flipped_long_to_short_is_all_new_shares():
    assert position_day_pnl(D("-5"), D("10"), D("95"), D("100"), D("98")) == D("15")


def test_flat_position_has_no_pnl():
    assert position_day_pnl(D("0"), D("10"), D("105"), D("100"), D("90")) == D("0")


def test_fractional_quantities_stay_exact():
    got = position_day_pnl(D("0.123456"), D("0.1"), D("105.01"), D("100.00"), D("104.50"))
    assert got == D("0.1") * D("5.01") + D("0.023456") * D("0.51")
