from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.engine.indicators import NY
from mytrader.engine.setups import SETUPS, MarketContext, build_context, cumulative_vwaps
from mytrader.models import Bar

# 2026-11-05 is a Thursday on EST (UTC-5): the open, 9:30 ET, is 14:30 UTC.
OPEN_UTC = datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc)
AFTER_CLOSE = datetime(2026, 11, 5, 21, 30, tzinfo=timezone.utc)  # 16:30 ET


def at(minute):
    return OPEN_UTC + timedelta(minutes=minute)


PAST_FIRST_HIT = at(18) + timedelta(seconds=1)  # a hit on bar 15 ended at 16: fresh until 18


def mb(minute, close, vol=100, high=None, low=None, open_=None):
    c = D(close)
    return Bar("XYZ", at(minute), D(open_) if open_ else c, D(high) if high else c,
               D(low) if low else c, c, vol)


def opening_bars():
    """Minutes 0-14: every bar spans 99-101, so the opening range is 99-101 and VWAP is 100."""
    return [mb(m, 100, high=101, low=99) for m in range(15)]


def ctx(bars, rvol="2", rvols=None, vwaps=None, now=None, daily=()):
    """A context the way build_context would make it, except `now` defaults to the end of the
    last bar and rvol is the same for every bar unless `rvols` gives one per bar."""
    now = now or bars[-1].ts + timedelta(minutes=1)
    rv = [None if r is None else D(r) for r in (rvols if rvols is not None else [rvol] * len(bars))]
    vw = cumulative_vwaps(bars) if vwaps is None else vwaps
    return MarketContext(
        symbol="XYZ", now=now, bars_1m=bars, daily=list(daily), prior=None,
        vwap=vw[-1] if vw else None, rvol=rv[-1] if rv else None, atr=None, vwaps=vw, rvols=rv)


def reflect_bar(b, pivot=100):
    p = 2 * D(pivot)
    return Bar(b.symbol, b.ts, p - b.open, p - b.low, p - b.high, p - b.close, b.volume)


def reflect_ctx(c, pivot=100):
    bars = [reflect_bar(b, pivot) for b in c.bars_1m]
    vw = cumulative_vwaps(bars)
    return MarketContext(c.symbol, c.now, bars, [reflect_bar(b, pivot) for b in c.daily], None,
                         vw[-1] if vw else None, c.rvol, None, vw, list(c.rvols))


# ---- opening range breakout ----

def test_orb_long_fires_on_close_above_range_with_volume():
    trig = SETUPS["orb_long"](ctx(opening_bars() + [mb(15, "101.5")], rvol="2"))
    assert trig.level == D("101")
    assert trig.stop_ref == D("100")
    assert (trig.setup, trig.style, trig.side) == ("orb_long", "intraday", "long")
    assert trig.reasons and all(r[0].isupper() and not r.endswith(".") for r in trig.reasons)


def test_orb_short_fires_below_range():
    trig = SETUPS["orb_short"](ctx(opening_bars() + [mb(15, "98.5")], rvol="2"))
    assert trig.level == D("99")
    assert trig.stop_ref == D("100")
    assert trig.side == "short"


def test_orb_needs_volume():
    assert SETUPS["orb_long"](ctx(opening_bars() + [mb(15, "101.5")], rvol="1.2")) is None
    assert SETUPS["orb_long"](ctx(opening_bars() + [mb(15, "101.5")], rvol="1.5")) is not None


def test_orb_not_before_the_range_completes():
    bars = [mb(m, 100, high=101, low=99) for m in range(11)] + [mb(11, "101.5")]
    assert SETUPS["orb_long"](ctx(bars)) is None
    # a gap that leaves the window unfinished is no range either
    assert SETUPS["orb_long"](ctx([mb(m, 100, high=101, low=99) for m in range(14)] + [mb(15, "101.5")])) is None


def test_orb_close_inside_the_range_does_not_fire():
    assert SETUPS["orb_long"](ctx(opening_bars() + [mb(15, "101")])) is None


def test_orb_long_needs_price_above_vwap():
    # a huge-volume spike bar drags VWAP (about 104.2) above its own 101.5 close
    spike = mb(15, "101.5", vol=10000, high=110, low=101)
    assert SETUPS["orb_long"](ctx(opening_bars() + [spike])) is None


def test_orb_short_needs_price_below_vwap():
    spike = mb(15, "98.5", vol=10000, high=99, low=90)
    assert SETUPS["orb_short"](ctx(opening_bars() + [spike])) is None


def test_orb_fires_only_on_the_first_bar_that_satisfies_it():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "102")]
    assert SETUPS["orb_long"](ctx(bars[:16])) is not None
    assert SETUPS["orb_long"](ctx(bars, now=PAST_FIRST_HIT)) is None  # bar 16 is fresh but isn't first


def test_orb_does_not_refire_after_returning_inside_the_range():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "100.5"), mb(17, "102")]
    assert SETUPS["orb_long"](ctx(bars[:16])) is not None
    assert SETUPS["orb_long"](ctx(bars, now=PAST_FIRST_HIT)) is None


def test_orb_does_not_refire_after_an_rvol_dip():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "102"), mb(17, "103")]
    rv = ["2"] * 15 + ["2", "1.0", "2"]
    assert SETUPS["orb_long"](ctx(bars, rvols=rv, now=PAST_FIRST_HIT)) is None


def test_orb_does_not_refire_after_a_history_hole():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "102"), mb(17, "103")]
    rv = ["2"] * 15 + ["2", None, "2"]
    assert SETUPS["orb_long"](ctx(bars, rvols=rv, now=PAST_FIRST_HIT)) is None


def test_orb_fires_late_when_earlier_bars_lacked_volume():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "102")]
    assert SETUPS["orb_long"](ctx(bars, rvols=["2"] * 15 + ["1.0", "2"])) is not None


def test_setup_ignores_future_bars():
    bars = opening_bars() + [mb(15, "100.5"), mb(16, "102")]
    assert SETUPS["orb_long"](ctx(bars, now=at(16))) is None  # bar 16 is not finished yet
    assert SETUPS["orb_long"](ctx(bars, now=at(17))) is not None


def test_a_bar_stamped_now_is_still_open_and_invisible():
    bars = opening_bars() + [mb(15, "101.5")]
    assert SETUPS["orb_long"](ctx(bars, now=at(15))) is None
    assert SETUPS["orb_long"](ctx(bars, now=at(16))) is not None
    built = build_context("XYZ", at(15), bars, [], {})
    assert built.bars_1m[-1].ts == at(14)


def test_a_stale_breakout_is_not_a_trigger():
    bars = opening_bars() + [mb(15, "101.5")]
    three_pm = datetime(2026, 11, 5, 20, 0, tzinfo=timezone.utc)
    assert SETUPS["orb_long"](ctx(bars, now=three_pm)) is None
    assert SETUPS["orb_long"](ctx(bars, now=at(18))) is not None  # ended 2 minutes ago: still fresh
    assert SETUPS["orb_long"](ctx(bars, now=at(18) + timedelta(seconds=1))) is None


def test_half_day_bars_after_the_early_close_are_ignored():
    # 2026-11-27 closes at 13:00 ET (18:00 UTC)
    def hb(h, m, price):
        c = D(price)
        return Bar("XYZ", datetime(2026, 11, 27, h, m, tzinfo=timezone.utc), c, c, c, c, 100)
    bars = [hb(17, 55, 100), hb(18, 5, 500)]  # 12:55 ET and 13:05 ET
    now = datetime(2026, 11, 27, 18, 10, tzinfo=timezone.utc)
    built = build_context("XYZ", now, bars, [], {})
    assert [b.ts.hour * 60 + b.ts.minute for b in built.bars_1m] == [17 * 60 + 55]
    assert built.vwap == D(100)


# ---- VWAP reclaim / loss ----

def vwap_series():
    # all volumes 100 and h=l=c, so VWAP is the running mean of the closes
    closes = [100, 98, 98, 98, 98, 98, 99, 99]
    return [mb(m, c) for m, c in enumerate(closes)]


def test_vwap_reclaim_fires_on_second_close_above():
    trig = SETUPS["vwap_reclaim_long"](ctx(vwap_series(), rvol="1.2"))
    assert trig.level == D("98.5")  # 788 / 8
    assert trig.stop_ref == D("98.5")
    assert (trig.setup, trig.style, trig.side) == ("vwap_reclaim_long", "intraday", "long")
    assert trig.reasons and all(r[0].isupper() for r in trig.reasons)


def test_vwap_reclaim_needs_two_consecutive_closes():
    assert SETUPS["vwap_reclaim_long"](ctx(vwap_series()[:7], rvol="2")) is None


def test_vwap_reclaim_needs_three_of_ten_bars_below():
    bars = [mb(m, c) for m, c in enumerate([100, 99, 99, 100, 100])]  # only two below VWAP
    assert SETUPS["vwap_reclaim_long"](ctx(bars, rvol="2")) is None


def test_vwap_reclaim_needs_volume():
    assert SETUPS["vwap_reclaim_long"](ctx(vwap_series(), rvol="1.1")) is None


def test_vwap_reclaim_window_is_the_bars_before_the_two_confirming_bars():
    # 3 qualifying bars among fewer than 10 is enough
    ok = [mb(m, c) for m, c in enumerate([100, 98, 98, 98, 99, 99])]
    assert SETUPS["vwap_reclaim_long"](ctx(ok, rvol="2")) is not None
    # the confirming bars themselves do not count toward the 3
    short = [mb(m, c) for m, c in enumerate([100, 98, 98, 99, 99])]
    assert SETUPS["vwap_reclaim_long"](ctx(short, rvol="2")) is None


def test_vwap_reclaim_ignores_below_bars_older_than_ten_before_the_confirmation():
    # VWAP pinned at 100; a close of exactly 100 is on neither side
    def run(dips_at):
        closes = [98 if i in dips_at else 100 for i in range(13)] + [101, 101]
        bars = [mb(m, c) for m, c in enumerate(closes)]
        return SETUPS["vwap_reclaim_long"](ctx(bars, vwaps=[D(100)] * len(bars)))
    assert run({0, 1, 2}) is None  # the dips are 11+ bars before the confirming pair
    assert run({3, 4, 5}) is not None  # same dips inside the 10-bar window


def test_vwap_reclaim_fires_only_on_the_first_bar_that_satisfies_it():
    bars = vwap_series() + [mb(8, 99)]
    late = at(10) + timedelta(seconds=1)  # the first hit is stale; bar 8 is fresh but isn't first
    assert SETUPS["vwap_reclaim_long"](ctx(bars, rvol="2", now=late)) is None


def test_vwap_does_not_fire_a_second_reclaim():
    closes = [100, 98, 98, 98, 98, 98, 99, 99] + [97] * 4 + [99, 99]
    bars = [mb(m, c) for m, c in enumerate(closes)]
    assert SETUPS["vwap_reclaim_long"](ctx(bars[:8], rvol="2")) is not None
    assert SETUPS["vwap_reclaim_long"](ctx(bars, rvol="2")) is None


def test_vwap_loss_short_fires_on_the_mirrored_series():
    trig = SETUPS["vwap_loss_short"](ctx([reflect_bar(b) for b in vwap_series()], rvol="1.2"))
    assert trig.level == D("101.5")
    assert trig.side == "short"
    assert SETUPS["vwap_loss_short"](ctx(vwap_series(), rvol="2")) is None


# ---- base breakout / breakdown ----

def weekdays_ending(last, n):
    out, d = [], last
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


def dbar(d, high, low, close, vol):
    return Bar("XYZ", datetime(d.year, d.month, d.day, tzinfo=NY), D(close), D(high), D(low), D(close), vol)


def base_daily(last_close="105", last_vol=1500, base_high="104", extra=()):
    """20 base sessions (range 100-104 around a 102 close, volume 1000) then the bar under test."""
    days = weekdays_ending(date(2026, 11, 5), 21 + len(extra))
    bars = [dbar(d, base_high if i == 7 else 104, 100, 102, 1000) for i, d in enumerate(days[:20])]
    bars += [dbar(d, *spec) for d, spec in zip(days[20:], list(extra) + [(last_close, 99, last_close, last_vol)])]
    return bars


def base_ctx(daily, now=AFTER_CLOSE):
    return MarketContext("XYZ", now, [], daily, None, None, None, None)


def test_base_breakout_fires_after_the_close_on_the_completed_bar():
    trig = SETUPS["base_breakout_long"](base_ctx(base_daily()))
    assert trig.level == D("104")
    assert trig.stop_ref == D("102")
    assert (trig.setup, trig.style, trig.side) == ("base_breakout_long", "swing", "long")
    assert trig.reasons and all(r[0].isupper() for r in trig.reasons)


def test_base_breakout_rejects_a_wide_base():
    # range 100-112 is 12, wider than 8% of the 102 close
    assert SETUPS["base_breakout_long"](base_ctx(base_daily(base_high="112", last_close="113"))) is None


def test_base_breakout_needs_volume_one_and_a_half_times_average():
    assert SETUPS["base_breakout_long"](base_ctx(base_daily(last_vol=1499))) is None
    assert SETUPS["base_breakout_long"](base_ctx(base_daily(last_vol=1500))) is not None


def test_base_breakout_needs_a_close_beyond_the_base():
    assert SETUPS["base_breakout_long"](base_ctx(base_daily(last_close="104"))) is None


def test_base_needs_twenty_sessions():
    assert SETUPS["base_breakout_long"](base_ctx(base_daily()[1:])) is None


def test_base_waits_for_the_session_close():
    during = datetime(2026, 11, 5, 19, 0, tzinfo=timezone.utc)  # 14:00 ET, bar unfinished
    assert SETUPS["base_breakout_long"](base_ctx(base_daily(), now=during)) is None


def test_base_fires_only_on_the_first_breakout_bar():
    daily = base_daily(last_close="106", last_vol=1600, extra=[("105", 99, "105", 1500)])
    # 11-04 was the first breakout; 11-05 continues it and does not fire again
    assert SETUPS["base_breakout_long"](base_ctx(daily)) is None
    assert SETUPS["base_breakout_long"](base_ctx(daily[:-1], now=datetime(2026, 11, 4, 21, 30, tzinfo=timezone.utc))) is not None


def test_base_breakdown_short_fires_on_the_mirrored_series():
    long_trig = SETUPS["base_breakout_long"](base_ctx(base_daily(last_close="105")))
    trig = SETUPS["base_breakdown_short"](reflect_ctx(base_ctx(base_daily(last_close="105"))))
    assert trig.level == 200 - long_trig.level
    assert trig.stop_ref == 200 - long_trig.stop_ref
    assert trig.side == "short"
    assert SETUPS["base_breakdown_short"](base_ctx(base_daily())) is None


# ---- cross-cutting ----

def test_short_mirror_is_symmetric():
    pairs = [
        ("orb_long", "orb_short", ctx(opening_bars() + [mb(15, "101.5")])),
        ("vwap_reclaim_long", "vwap_loss_short", ctx(vwap_series(), rvol="1.2")),
        ("base_breakout_long", "base_breakdown_short", base_ctx(base_daily())),
    ]
    for long_name, short_name, c in pairs:
        lg = SETUPS[long_name](c)
        sh = SETUPS[short_name](reflect_ctx(c))
        assert lg is not None and sh is not None, long_name
        assert sh.level == 200 - lg.level, long_name
        assert sh.stop_ref == 200 - lg.stop_ref, long_name
        assert (lg.side, sh.side) == ("long", "short")
        assert lg.style == sh.style
        assert len(lg.reasons) == len(sh.reasons)


def test_missing_rvol_means_no_trigger():
    assert SETUPS["orb_long"](ctx(opening_bars() + [mb(15, "101.5")], rvol=None)) is None
    assert SETUPS["orb_short"](ctx(opening_bars() + [mb(15, "98.5")], rvol=None)) is None
    assert SETUPS["vwap_reclaim_long"](ctx(vwap_series(), rvol=None)) is None
    assert SETUPS["vwap_loss_short"](ctx([reflect_bar(b) for b in vwap_series()], rvol=None)) is None


def test_missing_vwap_means_no_trigger():
    c = ctx(opening_bars() + [mb(15, "101.5")])
    no_vwap = ctx(c.bars_1m, vwaps=[None] * len(c.bars_1m))
    assert SETUPS["orb_long"](no_vwap) is None
    assert SETUPS["vwap_reclaim_long"](no_vwap) is None


def test_setups_registry_has_the_six_launch_setups():
    assert set(SETUPS) == {"orb_long", "orb_short", "vwap_reclaim_long", "vwap_loss_short",
                           "base_breakout_long", "base_breakdown_short"}


# ---- build_context ----

def history(per_minute, sessions=5, extra=None):
    """`sessions` prior days (2026-10-26 ...) whose cumulative volume at each minute is per_minute[m]."""
    days = weekdays_ending(date(2026, 11, 4), sessions)
    return {d: dict(per_minute) for d in days} | (extra or {})


def test_build_context_drops_bars_after_now_and_outside_the_session():
    pre = mb(-30, 50)  # 9:00 ET
    next_day = Bar("XYZ", at(0) + timedelta(days=1), D(1), D(1), D(1), D(1), 1)
    bars = [pre] + opening_bars() + [mb(15, "101.5"), next_day]
    c = build_context("XYZ", at(11), bars, [], {})
    assert [b.ts for b in c.bars_1m] == [at(m) for m in range(11)]
    assert c.vwap == D(100)
    assert c.rvol is None and c.rvols == [None] * 11


def test_build_context_excludes_todays_unfinished_daily_bar():
    daily = base_daily()  # last bar is 2026-11-05
    mid = build_context("XYZ", at(60), [], daily, {})
    assert len(mid.daily) == 20
    assert mid.prior.close == D(102) and mid.prior.high == D(104)
    done = build_context("XYZ", AFTER_CLOSE, [], daily, {})
    assert len(done.daily) == 21
    assert done.prior.close == D(102)  # prior is still the session before today


def test_build_context_atr_from_completed_daily_bars():
    days = weekdays_ending(date(2026, 11, 4), 14)
    daily = [dbar(d, 101, 99, 100, 1000) for d in days]  # true range 2 every day
    assert build_context("XYZ", at(5), [], daily, {}).atr == D(2)


def test_build_context_computes_rvol_and_prior_rvol_without_peeking_ahead():
    bars = opening_bars()[:11]  # minutes 0-10, 100 shares each: 1100 cumulative
    hist = history({10: 1000, 9: 500}, extra={
        date(2026, 11, 5): {10: 10**9, 9: 10**9},  # today's own row is never history
        date(2026, 11, 6): {10: 10**9, 9: 10**9},  # nor is a later session
    })
    c = build_context("XYZ", at(11), bars, [], hist)
    assert c.rvol == D("1.1")
    assert c.rvols[-2] == D("1000") / D("500")
    assert len(c.rvols) == len(c.vwaps) == len(c.bars_1m)


def test_build_context_rvol_none_with_too_little_history():
    c = build_context("XYZ", at(11), opening_bars()[:11], [], history({10: 1000, 9: 500}, sessions=4))
    assert c.rvol is None


def test_build_context_skips_sessions_missing_the_minute():
    hist = history({10: 1000, 9: 500}, sessions=5)
    del hist[min(hist)][10]
    assert build_context("XYZ", at(11), opening_bars()[:11], [], hist).rvol is None


def test_build_context_feeds_the_setups_end_to_end():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "102")]
    hist = history({14: 1500, 15: 800, 16: 850})
    first = build_context("XYZ", at(16), bars, [], hist)
    assert first.rvol == D(2)  # 1600 / 800
    assert SETUPS["orb_long"](first) is not None
    second = build_context("XYZ", PAST_FIRST_HIT, bars, [], hist)
    assert second.rvols[-2] == D(2)
    assert SETUPS["orb_long"](second) is None  # the first hit is stale, and bar 16 isn't first


def test_a_late_published_bar_does_not_lose_the_trigger():
    bars = opening_bars() + [mb(15, "101.5", high="101.6", low="101.4")]
    now = bars[-1].ts + timedelta(minutes=2, seconds=30)  # next bar not published yet
    assert SETUPS["orb_long"](ctx(bars, now=now)) is not None


def test_a_trigger_survives_a_late_bar_and_a_missed_scan():
    bars = opening_bars() + [mb(15, "101.5"), mb(16, "101.6")]
    assert SETUPS["orb_long"](ctx(bars, now=at(17) + timedelta(seconds=5))).level == D("101")


def test_a_first_hit_older_than_the_fresh_window_is_gone():
    bars = opening_bars() + [mb(15, "101.5")] + [mb(m, "101.6") for m in range(16, 20)]
    assert SETUPS["orb_long"](ctx(bars, now=at(20))) is None
