"""The live filters in the replay: in-play gaps, the score, and the market as it stood then."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.backtest.market import HistoricalMarket
from mytrader.backtest.runner import replay_intraday, replay_swing
from mytrader.config import Settings
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close, sessions_between
from tests.test_backtest import history, session_open_utc

S = Settings()
DAYS = sessions_between(date(2026, 6, 1), date(2026, 10, 2))


def daily(symbol, prices):
    return [
        Bar(symbol, session_open_utc(d).replace(hour=4, minute=0), D(p), D(p), D(p), D(p), 10 ** 6)
        for d, p in zip(DAYS, prices)
    ]


def rising(symbol):
    return daily(symbol, [100 + n for n in range(len(DAYS))])


def falling(symbol):
    return daily(symbol, [300 - n for n in range(len(DAYS))])


def minutes(symbol, day, prices):
    t = session_open_utc(day)
    return [Bar(symbol, t + timedelta(minutes=i), D(p), D(p), D(p), D(p), 1000) for i, p in enumerate(prices)]


def market_at(bars_by_symbol, day_index=-1, minute=None):
    market = HistoricalMarket(bars_by_symbol)
    close = session_close(DAYS[day_index])
    return market(close if minute is None else session_open_utc(DAYS[day_index]) + timedelta(minutes=minute))


def test_after_the_close_a_rising_market_reads_trend_up():
    regime, spy = market_at({"SPY": rising("SPY"), "QQQ": rising("QQQ")})
    assert regime.label == "Trend up" and spy > 0


def test_after_the_close_a_falling_market_reads_trend_down():
    regime, spy = market_at({"SPY": falling("SPY"), "QQQ": falling("QQQ")})
    assert regime.label == "Trend down" and spy < 0


def test_a_split_market_reads_choppy():
    assert market_at({"SPY": rising("SPY"), "QQQ": falling("QQQ")})[0].label == "Choppy"


def test_intraday_reading_uses_the_minute_price_against_the_prior_close():
    day = DAYS[-1]
    spy, qqq = rising("SPY")[:-1], rising("QQQ")[:-1]
    prior = spy[-1].close
    market = HistoricalMarket({"SPY": spy, "QQQ": qqq},
                              {"SPY": minutes("SPY", day, [prior, prior * 2]),
                               "QQQ": minutes("QQQ", day, [prior, prior * 2])})
    regime, change = market(session_open_utc(day) + timedelta(minutes=2))
    assert regime.label == "Trend up" and change == D(100)


def test_an_unfinished_minute_and_later_days_are_not_seen():
    day = DAYS[-2]
    full = {"SPY": falling("SPY"), "QQQ": falling("QQQ")}
    cut = {k: v[:-2] for k, v in full.items()}
    prior = cut["SPY"][-1].close
    bars = {s: minutes(s, day, [prior, prior + 1, prior * 3]) for s in ("SPY", "QQQ")}
    now = session_open_utc(day) + timedelta(minutes=2)  # the third bar is still open
    assert HistoricalMarket(full, bars)(now) == HistoricalMarket(cut, bars)(now)
    assert HistoricalMarket(full, bars)(now)[1] == ((prior + 1) / prior - 1) * 100


def test_no_market_data_gives_no_reading():
    assert HistoricalMarket({})(session_close(DAYS[-1])) == (None, None)


def flat_market(_now):
    return None, None


def test_replay_records_each_trades_score_and_gap():
    bars, days = history()
    results = replay_intraday("orb_long", "X", bars, days, S, market=flat_market)
    assert results and all(r.score is not None and r.gap_pct is not None for r in results)


def test_without_a_market_the_replay_is_unchanged():
    bars, days = history()
    plain = replay_intraday("orb_long", "X", bars, days, S)
    assert plain and all(r.score is None for r in plain)
    assert [r.r_multiple for r in plain] == [
        r.r_multiple for r in replay_intraday("orb_long", "X", bars, days, S, market=flat_market)
    ]


def test_min_gap_keeps_only_in_play_sessions():
    bars, days = history()
    days = [Bar(b.symbol, b.ts, b.open, b.high, b.low, b.close * D("1.05") if n % 2 else b.close, b.volume)
            for n, b in enumerate(days)]  # every other session now opens with a gap
    every = replay_intraday("orb_long", "X", bars, days, S, market=flat_market)
    floor = D(3)
    kept = replay_intraday("orb_long", "X", bars, days, S, market=flat_market, min_gap_pct=floor)
    assert 0 < len(kept) < len(every) and all(r.gap_pct >= floor for r in kept)


def test_a_weak_short_in_an_uptrend_is_dropped_as_it_is_live():
    from mytrader.engine.regime import Regime

    bars, days = history()
    choppy = Regime("Choppy", [], None, None, None, [], [], True)
    uptrend = Regime("Trend up", [], None, None, None, [], [], True)
    shorts = replay_intraday("orb_short", "X", bars, days, S, market=lambda _: (choppy, None))
    against = replay_intraday("orb_short", "X", bars, days, S, market=lambda _: (uptrend, None))
    assert shorts and len(against) < len(shorts) and all(r.score >= 65 for r in against)


def test_swing_replay_records_a_score():
    days = sessions_between(date(2026, 8, 3), date(2026, 10, 30))
    bars = []
    for n, day in enumerate(days):
        t = session_open_utc(day).replace(hour=4, minute=0)
        if n < 40:
            bars.append(Bar("X", t, D(100), D("101"), D("99"), D(100), 10 ** 6))
        elif n == 40:
            bars.append(Bar("X", t, D(100), D("104"), D("100"), D("103.5"), 5 * 10 ** 6))
        else:
            bars.append(Bar("X", t, D("101.2"), D("112"), D("101.1"), D("111"), 2 * 10 ** 6))
    results = replay_swing("base_breakout_long", "X", bars, S, market=flat_market)
    assert len(results) == 1 and results[0].score is not None
