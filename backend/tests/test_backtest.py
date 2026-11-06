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
    return RiskPlan(D("100"), D("100.5"), D(stop), D(target), D(2), 10, d, T0, D("103"), [])


def fb(i, open_, high, low, close):
    return Bar("X", T0 + timedelta(minutes=i), D(open_), D(high), D(low), D(close), 100)


def test_entry_is_next_bar_open_with_slippage():
    r = simulate("long", plan(), [fb(0, "100", "103", "100", "102")], T0)
    fill = D("100") * D("1.0005")
    exit_ = D("102") * D("0.9995")
    assert r.r_multiple == (exit_ - fill) / (fill - D("99"))


def test_same_bar_stop_and_target_counts_as_stop():
    r = simulate("long", plan(), [fb(0, "100", "103", "98", "100")], T0)
    assert r.outcome == "stop" and r.r_multiple < 0


def test_a_gap_through_the_stop_exits_at_the_open():
    bars = [fb(0, "100", "100.2", "99.9", "100"), fb(1, "97", "97", "96", "96.5")]
    r = simulate("long", plan(), bars, T0)
    assert r.outcome == "stop" and r.r_multiple < D("-2")


def test_no_exit_times_out_at_the_last_close():
    r = simulate("long", plan(), [fb(0, "100", "100.2", "99.9", "100.1")], T0)
    assert r.outcome == "timeout" and r.exit_at == T0


def test_no_next_bar_means_no_trade():
    assert simulate("long", plan(), [], T0) is None


def test_open_past_the_stop_means_no_trade():
    assert simulate("long", plan(), [fb(0, "98", "98", "97", "97")], T0) is None


def test_short_r_multiple_sign():
    p = RiskPlan(D("99.5"), D("100"), D("101"), D("98"), D(2), 10, D(1), T0, D("97"), [])
    win = simulate("short", p, [fb(0, "100", "100", "97.5", "98")], T0)
    assert win.outcome == "target" and win.r_multiple > 0
    loss = simulate("short", p, [fb(0, "100", "102", "99.9", "101")], T0)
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


def stats(trades, expectancy):
    z = D(0)
    return SetupStats(trades, z, z, z, D(expectancy), z)


def test_unknown_setup_is_not_allowed(engine):
    assert not is_live_allowed(engine, "orb_long")


def test_gate_needs_100_trades(engine):
    save_stats(engine, "orb_long", stats(99, "1"))
    assert not is_live_allowed(engine, "orb_long")
    save_stats(engine, "orb_long", stats(100, "1"))
    assert is_live_allowed(engine, "orb_long")


def test_gate_needs_positive_expectancy(engine):
    save_stats(engine, "orb_long", stats(500, "0"))
    assert not is_live_allowed(engine, "orb_long")


# --- replay against real setups, on seeded random sessions --------------------------------

DAYS = sessions_between(date(2026, 9, 1), date(2026, 10, 2))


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
                         min(b.low for b in bars), bars[-1].close, sum(b.volume for b in bars)))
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
    cut = minutes[: 390 * 18]
    early = replay_intraday("orb_long", "X", cut, daily[:18], S)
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
            daily.append(Bar("X", t, D(100), D("101"), D("99"), D(100), 1000))
        elif n == 40:
            daily.append(Bar("X", t, D(100), D("104"), D("100"), D("103.5"), 5000))
        else:
            daily.append(Bar("X", t, D("104"), D("112"), D("103.8"), D("111"), 2000))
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
