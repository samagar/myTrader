import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.backtest.stats import SetupStats
from mytrader.config import Settings
from mytrader.db import Base, make_engine
from mytrader.engine.engine import SignalEngine
from mytrader.engine.setup_stats import save_stats
from mytrader.engine.setups import SETUPS
from mytrader.engine.signals import SignalStore
from mytrader.models import Bar, Quote
from mytrader.portfolio.calendar import session_close, sessions_between
from mytrader.providers.alpaca import BadRequest
from mytrader.providers.base import ProviderError
from mytrader.providers.status import StatusRegistry
from mytrader.providers.yahoo_facts import UNKNOWN

DAY = date(2026, 11, 5)
OPEN = datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc)
SCAN = OPEN + timedelta(minutes=16, seconds=5)
GOOD = "orb_long"


def minute_bars(symbol, start=OPEN, minutes=16, volume=1000):
    """15 minutes inside 99-101, then a close above the range on heavy volume."""
    out = [Bar(symbol, start + timedelta(minutes=m), D(100), D(101), D(99), D(100), volume) for m in range(15)]
    if minutes > 15:
        out.append(Bar(symbol, start + timedelta(minutes=15), D("100.9"), D("101.6"), D("100.8"), D("101.5"), volume * 10))
    return out


def daily_bars(symbol):
    days = sessions_between(date(2026, 8, 3), date(2026, 11, 4))
    return [Bar(symbol, datetime(d.year, d.month, d.day, 5, tzinfo=timezone.utc), D(100), D(106), D(98), D(100), 10 ** 6) for d in days]


class Feed:
    """Stands in for the IEX bar provider, the daily cache and the IEX history cache."""

    def __init__(self, bad=(), minutes=16):
        self.bad, self.minutes, self.calls = set(bad), minutes, []

    async def intraday(self, symbols, timeframe, start, end):
        self.calls.append(("intraday", list(symbols)))
        if self.bad & set(symbols):
            raise BadRequest("refused")
        return {s: [b for b in minute_bars(s, minutes=self.minutes) if b.ts <= end] for s in symbols}

    async def daily(self, symbols, timeframe, start, end):
        return {s: daily_bars(s) for s in symbols}

    async def history(self, symbols, timeframe, start, end):
        out = {}
        for s in symbols:
            bars = []
            for d in sessions_between(date(2026, 10, 20), date(2026, 11, 4)):
                t = session_close(d) - timedelta(hours=6, minutes=30)
                bars += minute_bars(s, t, 15)
            out[s] = bars
        return out


class Facts:
    async def get(self, symbol):
        return UNKNOWN


class Quotes:
    async def get_quotes(self, symbols):
        return {s: Quote(s, D(100), D(100), SCAN) for s in symbols}


def view(stale=False, equity="100000"):
    return SimpleNamespace(is_stale=stale, equity=None if equity is None else D(equity))


@pytest.fixture
def db(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return e


def allow(db, *setups):
    for s in setups:
        save_stats(db, s, SetupStats(200, D("0.5"), D(2), D(-1), D("0.5"), D(5), D("0.4")))


def build(db, symbols=("AAA",), feed=None, stale=False, status=None, equity="100000", clock=None):
    feed = feed or Feed()
    status = status or StatusRegistry()
    status.ok("alpaca")
    scanner = SimpleNamespace(in_play=list(symbols), eligible=lambda s: s != "HELD")
    clock = clock or (lambda: SCAN)
    store = SignalStore(db, clock)
    return SignalEngine(
        store, scanner, SimpleNamespace(view=lambda: view(stale, equity)), SimpleNamespace(last=None), status,
        feed.intraday, feed.daily, feed.history, Facts(), Quotes(), Settings(), db, clock,
    )


async def test_breakout_makes_a_signal(db):
    allow(db, GOOD)
    made = await build(db).scan(SCAN)
    assert [(s.symbol, s.setup) for s in made] == [("AAA", GOOD)]
    assert made[0].paper is True


async def test_one_bad_symbol_does_not_stop_the_scan(db):
    allow(db, GOOD)
    feed = Feed(bad=["BAD1"])
    made = await build(db, ("AAA", "ZYNE^", "BAD1", "BBB"), feed).scan(SCAN)
    assert {s.symbol for s in made} == {"AAA", "BBB"}
    asked = [s for _, symbols in feed.calls for s in symbols]
    assert "ZYNE^" not in asked  # a symbol Alpaca can't accept never joins a batch
    assert len(feed.calls) <= 5  # a refused batch is halved, not retried one at a time


async def test_a_provider_outage_is_not_retried_symbol_by_symbol(db):
    allow(db, GOOD)
    calls = []

    async def down(symbols, *a):
        calls.append(symbols)
        raise ProviderError("down")

    feed = Feed()
    feed.intraday = down
    assert await build(db, ("AAA", "BBB", "CCC"), feed).scan(SCAN) == []
    assert len(calls) == 1


async def test_holdings_outside_the_universe_make_no_signals(db):
    allow(db, GOOD)
    assert await build(db, ("HELD",)).scan(SCAN) == []


async def test_a_failed_history_load_is_tried_again(db):
    allow(db, GOOD)
    feed = Feed()
    real, calls = feed.history, []

    async def flaky(symbols, *a):
        calls.append(symbols)
        return {} if len(calls) == 1 else await real(symbols, *a)

    feed.history = flaky
    e = build(db, feed=feed)
    await e.scan(SCAN)
    assert len(await e.scan(SCAN + timedelta(seconds=30))) == 1


async def test_no_signals_while_stale(db):
    allow(db, GOOD)
    assert await build(db, stale=True).scan(SCAN) == []


async def test_no_signals_while_alpaca_is_down(db):
    allow(db, GOOD)
    e = build(db)
    e._status.failed("alpaca", ProviderError("x"))
    assert await e.scan(SCAN) == []


async def test_no_signals_with_unknown_equity(db):
    allow(db, GOOD)
    assert await build(db, equity=None).scan(SCAN) == []


async def test_setup_without_gate_is_skipped(db):
    assert await build(db).scan(SCAN) == []


async def test_setup_losing_over_last_30_is_paused(db):
    allow(db, GOOD)
    e = build(db)
    e._store.record = lambda **kw: SetupStats(30, D("0.2"), D(1), D(-1), D("-0.4"), D(9))
    assert await e.scan(SCAN) == []
    assert GOOD in e.paused_setups()


async def test_a_few_recent_losses_do_not_pause(db):
    allow(db, GOOD)
    e = build(db)
    e._store.record = lambda **kw: SetupStats(29, D("0"), D(0), D(-1), D("-1"), D(9))
    assert len(await e.scan(SCAN)) == 1


async def test_restart_rebuilds_opening_range_and_makes_no_duplicates(db):
    allow(db, GOOD)
    assert len(await build(db).scan(SCAN)) == 1
    assert await build(db).scan(SCAN) == []


async def test_scan_skips_a_holiday(db):
    allow(db, GOOD)
    thanksgiving = datetime(2026, 11, 26, 16, 0, tzinfo=timezone.utc)
    assert await build(db, clock=lambda: thanksgiving).scan(thanksgiving) == []


async def test_open_signals_resolve_from_bars(db):
    allow(db, GOOD)
    e = build(db)
    made = await e.scan(SCAN)
    later = Bar("AAA", SCAN + timedelta(minutes=2), D("101.4"), D("110"), D("101.3"), D("109"), 10)
    e.resolve_bars({"AAA": [later]})
    assert next(s for s in e._store.today() if s.id == made[0].id).state == "target"


async def test_tick_resolves_only_open_symbols(db):
    allow(db, GOOD)
    e = build(db)
    await e.scan(SCAN)
    assert e.on_tick(Quote("ZZZ", D(1), D(1), SCAN)) is False
    assert e.on_tick(Quote("AAA", D("101.5"), D(100), SCAN)) is True


async def test_volume_history_is_loaded_once_a_day(db):
    allow(db, GOOD)
    calls = []
    feed = Feed()
    real = feed.history

    async def counted(*a):
        calls.append(a)
        return await real(*a)

    feed.history = counted
    e = build(db, feed=feed)
    await e.scan(SCAN)
    await e.scan(SCAN + timedelta(minutes=1))
    assert len(calls) == 1


async def test_nightly_swing_scan_finds_a_base(db):
    allow(db, "base_breakout_long")
    after = datetime(2026, 11, 5, 21, 30, tzinfo=timezone.utc)
    days = sessions_between(date(2026, 8, 3), DAY)

    def bars(symbol):
        out = []
        for d in days:
            t = datetime(d.year, d.month, d.day, 5, tzinfo=timezone.utc)
            if d == DAY:
                out.append(Bar(symbol, t, D(100), D(104), D(100), D("103.5"), 5000))
            else:
                out.append(Bar(symbol, t, D(100), D(101), D(99), D(100), 1000))
        return out

    feed = Feed()

    async def daily(symbols, timeframe, start, end):
        return {s: bars(s) for s in symbols}

    feed.daily = daily
    made = await build(db, feed=feed, clock=lambda: after).scan_swing(["AAA"], after)
    assert [(s.symbol, s.style) for s in made] == [("AAA", "swing")]


async def test_a_fresh_database_needs_no_setup(tmp_path):
    fresh = make_engine(f"sqlite:///{tmp_path}/fresh.db")
    assert await build(fresh).scan(SCAN) == []


def guarded(db, g, sent, **kw):
    e = build(db, **kw)
    e._goals = lambda: g

    async def notify(signal):
        sent.append(signal)

    e._notify = notify
    return e


def goals_view(**kw):
    base = dict(today_known=True, goal_hit=False, loss_limit_hit=False, alerts_allowed=True,
                loss_limit_used_usd=D(0), loss_limit_usd=D(500))
    return SimpleNamespace(**{**base, **kw})


async def test_paused_guard_makes_no_signals(db):
    allow(db, GOOD)
    assert await guarded(db, goals_view(loss_limit_hit=True), []).scan(SCAN) == []


async def test_goal_hit_drops_signals_under_90(db):
    allow(db, GOOD)
    assert await guarded(db, goals_view(goal_hit=True), []).scan(SCAN) == []


async def test_signal_alert_at_80_not_79(db, monkeypatch):
    from mytrader.engine import engine as module
    from mytrader.engine.score import Check, Scored

    allow(db, GOOD)
    for points, expected in ((79, 0), (80, 1)):
        sent = []
        monkeypatch.setattr(module, "score", lambda *a, p=points, **k: Scored(p, [Check(True, "x")]))
        e = guarded(db, goals_view(), sent)
        e._store.add = lambda *a, p=points, **k: SimpleNamespace(score=p, symbol="AAA")
        await e.scan(SCAN)
        assert len(sent) == expected


async def test_unknown_guard_shows_signals_but_sends_no_alert(db):
    allow(db, GOOD)
    sent = []
    made = await guarded(db, goals_view(today_known=False), sent).scan(SCAN)
    assert len(made) == 1 and sent == []


async def test_finish_day_ends_intraday_signals_after_the_close(db):
    from datetime import datetime, timezone

    allow(db, GOOD)
    e = build(db)
    await e.scan(SCAN)
    e._store.resolve_tick("AAA", D("101.5"), SCAN + timedelta(seconds=30))
    await e.finish_day(datetime(2026, 11, 5, 21, 5, tzinfo=timezone.utc))
    assert e._store.open() == []


async def test_signals_left_open_are_walked_through_missed_days(db):
    from datetime import datetime, timezone

    allow(db, "base_breakout_long")
    e = build(db)
    plan = SimpleNamespace(entry_low=D(100), entry_high=D("100.5"), stop=D(99), target=D(103), reward_risk=D(2),
                           shares=1, risk_usd=D(1), valid_until=SCAN + timedelta(days=1), invalidate_price=D(101), warnings=[])
    trig = SimpleNamespace(setup="base_breakout_long", style="swing", side="long", reasons=[])
    s = e._store.add("AAA", trig, plan, SimpleNamespace(score=70, checklist=[]), True)
    next_day = datetime(2026, 11, 6, 5, tzinfo=timezone.utc)
    feed = Feed()

    async def daily(symbols, timeframe, start, end):
        return {"AAA": [Bar("AAA", next_day, D("100.2"), D(104), D(100), D(103), 1)]}

    e._daily = daily
    later = datetime(2026, 11, 9, 15, 0, tzinfo=timezone.utc)
    await e._catch_up(later)
    assert e._store.get(s.id).state == "target"


# --- the one Practice rule -------------------------------------------------------------------

class GapFeed(Feed):
    """Yesterday closed at 96, so today's 100 open is a gap of over 4%, on heavy volume."""

    async def intraday(self, symbols, timeframe, start, end):
        return {s: minute_bars(s, volume=5000) for s in symbols}

    async def daily(self, symbols, timeframe, start, end):
        return {
            s: [Bar(b.symbol, b.ts, b.open, b.high, b.low, D(96), b.volume) for b in daily_bars(s)]
            for s in symbols
        }


def practice(db, feed, label="Trend up", paper=True):
    engine = build(db, feed=feed)
    engine._regime = SimpleNamespace(last=SimpleNamespace(label=label))
    engine._settings = Settings(signals={"paper_mode": paper})
    return engine


async def test_the_practice_rule_signals_on_a_gap_with_a_high_score(db):
    made = await practice(db, GapFeed()).scan(SCAN)
    assert [(s.setup, s.paper) for s in made] == [(GOOD, True)] and made[0].score >= 80


async def test_the_practice_rule_needs_a_gap(db):
    assert await practice(db, Feed()).scan(SCAN) == []


async def test_the_practice_rule_needs_a_high_score(db):
    assert await practice(db, GapFeed(), label="Trend down").scan(SCAN) == []


async def test_the_practice_rule_never_runs_with_practice_mode_off(db):
    assert await practice(db, GapFeed(), paper=False).scan(SCAN) == []


async def test_a_paused_setup_stays_off_under_the_practice_rule(db):
    e = practice(db, GapFeed())
    e.paused_setups = lambda: [GOOD]
    assert await e.scan(SCAN) == []


async def test_only_opening_range_longs_get_the_practice_rule(db):
    assert practice(db, GapFeed())._usable(list(SETUPS)) == [GOOD]
