import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.backtest.runner import (
    EQUITY,
    TradeResult,
    replay_intraday,
    replay_swing,
    simulate,
)
from mytrader.backtest.stats import SetupStats, summarize
from mytrader.config import Settings
from mytrader.db import Base, make_engine
from mytrader.engine.risk import RiskPlan, plan_trade
from mytrader.engine.setup_stats import is_live_allowed, save_stats
from mytrader.engine.setups import (
    SETUPS,
    build_context,
    first_trigger_bar,
    session_volume_curve,
)
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close, sessions_between
from mytrader.providers.yahoo_facts import UNKNOWN

S = Settings()
T0 = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


def plan(stop="99", target="102"):
    d = D(1)
    return RiskPlan(D("100"), D("100.5"), D(stop), D(target), D(2), 10, d, T0 + timedelta(hours=1), D("103"), [])


def fb(i, open_, high, low, close):
    return Bar("X", T0 + timedelta(minutes=i), D(open_), D(high), D(low), D(close), 100)


CREATED = T0 - timedelta(minutes=1)


def r_of(entry, exit_, stop, sign=1):
    fill = D(entry) * (1 + sign * D("0.0005"))
    out = D(exit_) * (1 - sign * D("0.0005"))
    return (out - fill) * sign / abs(D(entry) - D(stop))


def test_entry_needs_a_touch_of_the_zone_and_fills_at_the_worst_price():
    r = simulate("long", plan(), [fb(0, "100.2", "103", "100.1", "102")], CREATED)
    assert r.outcome == "target" and r.r_multiple == r_of("100.5", "102", "99")


def test_no_touch_means_no_trade():
    assert simulate("long", plan(), [fb(0, "100.7", "100.9", "100.6", "100.8")], CREATED) is None


def test_price_running_past_the_zone_means_no_trade():
    bars = [fb(0, "101", "103.5", "101", "103"), fb(1, "103", "103", "100.2", "100.3")]
    assert simulate("long", plan(), bars, CREATED) is None


def test_after_valid_until_means_no_trade():
    p = RiskPlan(D("100"), D("100.5"), D("99"), D("102"), D(2), 10, D(1), T0, D("103"), [])
    assert simulate("long", p, [fb(5, "100.2", "100.3", "100.1", "100.2")], CREATED) is None


def test_same_bar_stop_and_target_counts_as_stop():
    r = simulate("long", plan(), [fb(0, "100.2", "103", "98", "100")], CREATED)
    assert r.outcome == "stop" and r.r_multiple < 0


def test_a_gap_through_the_stop_exits_at_the_open():
    bars = [fb(0, "100.2", "100.3", "100.1", "100.2"), fb(1, "97", "97", "96", "96.5")]
    r = simulate("long", plan(), bars, CREATED)
    assert r.outcome == "stop" and r.r_multiple == r_of("100.5", "97", "99")


def test_no_exit_times_out_at_the_last_close():
    r = simulate("long", plan(), [fb(0, "100.2", "100.3", "100.1", "100.2")], CREATED)
    assert r.outcome == "timeout" and r.exit_at == T0


def test_no_next_bar_means_no_trade():
    assert simulate("long", plan(), [], CREATED) is None


def test_short_r_multiple_sign():
    p = RiskPlan(D("99.5"), D("100"), D("101"), D("98"), D(2), 10, D(1), T0 + timedelta(hours=1), D("97"), [])
    win = simulate("short", p, [fb(0, "99.8", "99.9", "97.9", "98")], CREATED)
    assert win.outcome == "target" and win.r_multiple > 0
    loss = simulate("short", p, [fb(0, "99.8", "102", "99.7", "101")], CREATED)
    assert loss.outcome == "stop" and loss.r_multiple < 0


def result(r):
    return TradeResult(T0, T0, D(r), "target" if D(r) > 0 else "stop")


def test_expectancy_and_drawdown_on_known_list():
    s = summarize([result(x) for x in ("2", "-1", "-1", "3", "-1")])
    assert s.trades == 5 and s.win_rate == D("0.4")
    assert s.avg_win_r == D("2.5") and s.avg_loss_r == D("-1")
    assert s.expectancy_r == D("0.4") and s.max_drawdown_r == D("2")


def test_summary_of_nothing_has_no_edge():
    assert summarize([]).trades == 0 and summarize([]).expectancy_r == D(0)


@pytest.fixture
def engine(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return e


def stats(trades, expectancy, worst_half="1"):
    z = D(0)
    return SetupStats(trades, z, z, z, D(expectancy), z, D(worst_half))


def test_unknown_setup_is_not_allowed(engine):
    assert not is_live_allowed(engine, "orb_long")


def test_gate_needs_100_trades(engine):
    save_stats(engine, "orb_long", stats(99, "1"))
    assert not is_live_allowed(engine, "orb_long")
    save_stats(engine, "orb_long", stats(100, "1"))
    assert is_live_allowed(engine, "orb_long")


def test_gate_needs_a_real_margin(engine):
    save_stats(engine, "orb_long", stats(500, "0.04"))
    assert not is_live_allowed(engine, "orb_long")
    save_stats(engine, "orb_long", stats(500, "0.05"))
    assert is_live_allowed(engine, "orb_long")


def test_gate_needs_an_edge_in_both_halves(engine):
    save_stats(engine, "orb_long", stats(500, "0.5", worst_half="-0.1"))
    assert not is_live_allowed(engine, "orb_long")


def test_worst_half_is_the_weaker_half():
    assert summarize([result(x) for x in ("3", "3", "-1", "-1")]).worst_half_r == D(-1)


# --- replay against real setups, on seeded random sessions --------------------------------

DAYS = sessions_between(date(2026, 8, 3), date(2026, 10, 2))


def session_open_utc(day):
    return session_close(day) - timedelta(hours=6, minutes=30)


def random_day(rng, day, start):
    """A session with a real chance of breakouts and VWAP crosses."""
    price, drift, out = start, D(str(rng.uniform(-0.03, 0.03))), []
    busy = 4 if rng.random() < 0.4 else 1  # some sessions trade far above normal
    open_at = session_open_utc(day)
    for m in range(390):
        step = drift + D(str(rng.uniform(-0.25, 0.25)))
        close = (price + step).quantize(D("0.01"))
        hi, lo = max(price, close) + D("0.03"), min(price, close) - D("0.03")
        volume = rng.randint(50, 300) * busy
        out.append(Bar("X", open_at + timedelta(minutes=m), price, hi, lo, close, volume))
        price = close
    return out


def history(seed=1):
    rng = random.Random(seed)
    minutes, daily, price = [], [], D("100")
    for day in DAYS:
        bars = random_day(rng, day, price)
        minutes += bars
        daily.append(Bar("X", bars[0].ts, bars[0].open, max(b.high for b in bars),
                         min(b.low for b in bars), bars[-1].close, 10 ** 6))
        price = bars[-1].close
    return minutes, daily


def naive_replay(setup, minutes, daily):
    """The definition: one bar at a time through the live builder."""
    days = {}
    for b in minutes:
        days.setdefault((b.ts - timedelta(hours=5)).date(), []).append(b)
    order = sorted(days)
    fired = []
    for n, day in enumerate(order):
        if n < 20:
            continue  # the as-of liquidity filter needs 20 sessions of history
        hist = {d: session_volume_curve(days[d]) for d in order[max(0, n - 20):n]}
        for i, b in enumerate(days[day]):
            now = b.ts + timedelta(minutes=1)
            ctx = build_context("X", now, days[day][: i + 1], daily, hist)
            if SETUPS[setup](ctx) is not None:
                fired.append(b.ts)
                break
    return fired


@pytest.mark.parametrize("setup", ["orb_long", "orb_short", "vwap_reclaim_long", "vwap_loss_short"])
def test_fast_replay_finds_the_same_triggers_as_stepping_every_bar(setup):
    minutes, daily = history()
    fast = []

    def record(ts):
        fast.append(ts)

    replay_intraday(setup, "X", minutes, daily, S, on_trigger=record)
    assert fast == naive_replay(setup, minutes, daily) and fast


def test_no_look_ahead_truncated_history_gives_same_early_trades():
    minutes, daily = history()
    full = replay_intraday("orb_long", "X", minutes, daily, S)
    cut = minutes[: 390 * 34]
    early = replay_intraday("orb_long", "X", cut, daily[:34], S)
    assert early and early == full[: len(early)]


def test_rvol_history_comes_from_the_same_feed():
    minutes, daily = history()
    doubled = [Bar(b.symbol, b.ts, b.open, b.high, b.low, b.close, b.volume * 2) for b in minutes]
    # every bar on one feed scaled the same way: relative volume can't change
    assert replay_intraday("orb_long", "X", minutes, daily, S) == replay_intraday("orb_long", "X", doubled, daily, S)


def test_session_volume_curve_carries_quiet_minutes():
    day = DAYS[0]
    t = session_open_utc(day)
    bars = [Bar("X", t, D(1), D(1), D(1), D(1), 100), Bar("X", t + timedelta(minutes=3), D(1), D(1), D(1), D(1), 50)]
    curve = session_volume_curve(bars)
    assert curve[0] == 100 and curve[2] == 100 and curve[3] == 150 and curve[389] == 150


def test_swing_replay_trades_a_real_base_breakout():
    days = sessions_between(date(2026, 8, 3), date(2026, 10, 30))
    daily = []
    for n, day in enumerate(days):
        t = session_open_utc(day).replace(hour=4, minute=0)
        if n < 40:
            daily.append(Bar("X", t, D(100), D("101"), D("99"), D(100), 10 ** 6))
        elif n == 40:
            daily.append(Bar("X", t, D(100), D("104"), D("100"), D("103.5"), 5 * 10 ** 6))
        else:
            daily.append(Bar("X", t, D("101.2"), D("112"), D("101.1"), D("111"), 2 * 10 ** 6))
    results = replay_swing("base_breakout_long", "X", daily, S)
    assert len(results) == 1 and results[0].outcome == "target" and results[0].r_multiple > 0


def test_equity_is_a_fixed_sizing_base():
    assert EQUITY == D("100000")


def test_intraday_runs_on_the_most_liquid_names_and_swing_on_everything():
    from mytrader.backtest.__main__ import pick_symbols
    from mytrader.engine.universe import UniverseMember

    members = [UniverseMember(f"S{i}", D(i), True, True) for i in range(150)]
    assert pick_symbols(members, "orb_long")[:2] == ["S149", "S148"]
    assert len(pick_symbols(members, "orb_long")) == 100
    assert len(pick_symbols(members, "base_breakout_long")) == 150


def test_backtest_windows():
    from mytrader.backtest.__main__ import window

    now = datetime(2026, 11, 6, tzinfo=timezone.utc)
    assert window("orb_long", now)[0] == now - timedelta(days=365)
    assert window("base_breakout_long", now)[0] == datetime(2016, 1, 1, tzinfo=timezone.utc)


def test_a_name_too_thin_at_the_time_is_not_tested():
    minutes, daily = history()
    thin = [Bar(b.symbol, b.ts, b.open, b.high, b.low, b.close, 100) for b in daily]
    assert replay_intraday("orb_long", "X", minutes, thin, S) == []


def test_backtest_writes_to_the_same_database_the_app_reads():
    from mytrader.backtest.__main__ import results_database
    from mytrader.container import database_url

    assert results_database(S) == database_url(S.database_url)
    assert "/data/mytrader.db" in results_database(S) and results_database(S) != S.database_url
