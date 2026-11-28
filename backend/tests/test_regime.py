from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from mytrader.config import Settings
from mytrader.engine.regime import SECTORS, IndexState, Regime, RegimeService, classify
from mytrader.models import Bar, Quote
from mytrader.providers.base import ProviderError
from mytrader.providers.status import StatusRegistry


def up(sym, vwap=D("100")):
    return IndexState(sym, D("110"), vwap, D("105"), D("100"))


def down(sym, vwap=D("120")):
    return IndexState(sym, D("90"), vwap, D("95"), D("100"))


def test_trend_up():
    assert classify(up("SPY"), up("QQQ"), D("14"), D("-0.4")).label == "Trend up"


def test_trend_down():
    assert classify(down("SPY"), down("QQQ"), D("14"), D("0")).label == "Trend down"


def test_split_indexes_are_choppy():
    assert classify(up("SPY"), down("QQQ"), D("14"), D("0")).label == "Choppy"


def test_high_rising_vix_blocks_trend_up():
    r = classify(up("SPY"), up("QQQ"), D("26"), D("2"))
    assert r.label == "Choppy" and any("VIX" in x for x in r.reasons)


def test_high_falling_vix_does_not_block():
    assert classify(up("SPY"), up("QQQ"), D("26"), D("-1")).label == "Trend up"


def test_high_rising_vix_does_not_block_trend_down():
    assert classify(down("SPY"), down("QQQ"), D("30"), D("2")).label == "Trend down"


def test_no_vix_still_classifies_and_flags_partial():
    r = classify(up("SPY"), up("QQQ"), None, None)
    assert r.label == "Trend up" and r.partial


def test_after_hours_uses_averages_only():
    r = classify(up("SPY", vwap=None), up("QQQ", vwap=None), D("14"), D("0"))
    assert r.label == "Trend up" and not r.partial


def test_price_equal_to_level_is_neither_above_nor_below():
    spy = IndexState("SPY", D("100"), D("100"), D("90"), D("90"))
    assert classify(spy, up("QQQ"), D("14"), D("0")).label == "Choppy"


def test_unknown_averages_are_never_above_or_below():
    spy = IndexState("SPY", D("110"), D("100"), None, None)
    r = classify(spy, up("QQQ"), D("14"), D("0"))
    assert r.label == "Choppy" and r.partial
    assert any("incomplete" in x.lower() for x in r.reasons)


def test_one_average_missing_is_incomplete_too():
    spy = IndexState("SPY", D("110"), D("100"), D("105"), None)
    assert classify(spy, up("QQQ"), D("14"), D("0")).partial


# ---- service ---------------------------------------------------------------------------
UTC = timezone.utc
NOW_OPEN = datetime(2026, 11, 5, 16, 0, tzinfo=UTC)  # 11:00 ET Thursday, regular session
NOW_CLOSED = datetime(2026, 11, 5, 23, 0, tzinfo=UTC)  # 18:00 ET, after close
NOW_WEEKEND = datetime(2026, 11, 7, 16, 0, tzinfo=UTC)


class FakeBars:
    def __init__(self, daily_close=D("100"), minute_price=D("100"), n_daily=60, fail=False):
        self.calls, self.fail = [], fail
        self.daily_close, self.minute_price, self.n_daily = daily_close, minute_price, n_daily

    async def get_bars(self, symbols, timeframe, start, end):
        self.calls.append((tuple(symbols), timeframe, start, end))
        if self.fail:
            raise ProviderError("down")
        out = {}
        for s in symbols:
            if timeframe == "1Min":
                ts = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
                p = self.minute_price
                out[s] = [Bar(s, ts, p, p, p, p, 100)]
            else:
                bars = []
                for i in range(self.n_daily):
                    ts = datetime(2026, 11, 5, 5, 0, tzinfo=UTC) - timedelta(days=self.n_daily - i)
                    bars.append(Bar(s, ts, self.daily_close, self.daily_close, self.daily_close,
                                    self.daily_close, 1))
                # today's unfinished daily bar, wildly different
                bars.append(Bar(s, datetime(2026, 11, 5, 5, 0, tzinfo=UTC), D(1), D(1), D(1), D(1), 1))
                out[s] = bars
        return out


class FakeQuotes:
    def __init__(self, price=D("110"), sectors=None, fail=False, drop=()):
        self.price, self.fail, self.drop = price, fail, drop
        self.sectors = sectors or {s: D(i) for i, s in enumerate(SECTORS)}  # pct move per ETF

    async def get_quotes(self, symbols):
        if self.fail:
            raise ProviderError("quotes down")
        out = {}
        for s in symbols:
            if s in self.drop:
                continue
            if s in SECTORS:
                out[s] = Quote(s, D(100) + self.sectors[s], D(100), NOW_OPEN)
            else:
                out[s] = Quote(s, self.price, D(100), NOW_OPEN)
        return out


class FakeYahoo:
    def __init__(self, v=(D("14"), D("-0.5"))):
        self.v = v

    async def get_vix(self):
        return self.v


def svc(bars=None, quotes=None, yahoo=None, now=NOW_OPEN):
    status = StatusRegistry()
    clock = {"now": now}
    s = RegimeService(bars or FakeBars(), quotes or FakeQuotes(), yahoo or FakeYahoo(), status,
                      Settings(), clock=lambda: clock["now"])
    return s, status, clock


async def test_refresh_trend_up_in_session():
    s, status, _ = svc()
    r = await s.refresh()
    assert r.label == "Trend up" and not r.partial
    assert r.vix == D("14") and r.vix_change == D("-0.5")
    assert r.sectors_up == 10  # moves 0..10; the 0 is not above prior close
    assert r.leaders == ["XLC", "XLRE", "XLB"] and r.laggards == ["XLK", "XLF", "XLV"]
    assert status.snapshot()["alpaca"].state == "live"


async def test_daily_average_excludes_todays_unfinished_bar():
    bars = FakeBars()
    s, _, _ = svc(bars=bars)
    r = await s.refresh()
    # a 60 x 100 history would be spoiled by the 1.0 bar if it were included
    assert r.label == "Trend up"
    daily = [c for c in bars.calls if c[1] == "1Day"][0]
    assert daily[2] < NOW_OPEN - timedelta(days=75)


async def test_short_daily_history_is_choppy_incomplete():
    s, _, _ = svc(bars=FakeBars(n_daily=30))
    r = await s.refresh()
    assert r.label == "Choppy" and r.partial and any("incomplete" in x.lower() for x in r.reasons)


async def test_after_close_uses_averages_without_partial():
    s, _, _ = svc(now=NOW_CLOSED)
    r = await s.refresh()
    assert r.label == "Trend up" and not r.partial


async def test_weekend_is_not_a_session():
    s, _, _ = svc(now=NOW_WEEKEND)
    r = await s.refresh()
    assert r.label == "Trend up" and not r.partial


async def test_vwap_missing_in_session_sets_partial():
    class NoMinute(FakeBars):
        async def get_bars(self, symbols, timeframe, start, end):
            out = await super().get_bars(symbols, timeframe, start, end)
            return {s: ([] if timeframe == "1Min" else b) for s, b in out.items()}

    s, _, _ = svc(bars=NoMinute())
    r = await s.refresh()
    assert r.partial and r.label == "Trend up"


async def test_first_failure_is_choppy_partial_and_does_not_raise():
    s, status, _ = svc(bars=FakeBars(fail=True))
    r = await s.refresh()
    assert r.label == "Choppy" and r.partial and r.reasons
    assert status.snapshot()["alpaca"].state == "down"


async def test_failure_keeps_last_regime_marked_partial():
    s, status, _ = svc()
    good = await s.refresh()
    s._quotes.fail = True
    r = await s.refresh()
    assert r.label == good.label and r.partial and r.leaders == good.leaders
    assert r.reasons != good.reasons
    assert status.snapshot()["alpaca"].state == "down"


async def test_yahoo_failure_sets_vix_none_and_status():
    s, status, _ = svc(yahoo=FakeYahoo(None))
    r = await s.refresh()
    assert r.vix is None and r.vix_change is None and r.partial
    assert status.snapshot()["yahoo"].state == "down"


async def test_missing_sector_quotes_leave_breadth_unknown():
    s, _, _ = svc(quotes=FakeQuotes(drop=("XLK",)))
    r = await s.refresh()
    assert r.sectors_up is None and r.partial


async def test_leaders_and_laggards_by_percent_change():
    moves = {s: D(0) for s in SECTORS}
    moves.update({"XLK": D(5), "XLF": D(3), "XLV": D(2), "XLE": D(-4), "XLU": D(-3), "XLP": D(-2)})
    s, _, _ = svc(quotes=FakeQuotes(sectors=moves))
    r = await s.refresh()
    assert r.leaders == ["XLK", "XLF", "XLV"]
    assert r.laggards == ["XLE", "XLU", "XLP"]
    assert r.sectors_up == 3


async def test_missing_index_quote_is_choppy_partial():
    s, _, _ = svc(quotes=FakeQuotes(drop=("QQQ",)))
    r = await s.refresh()
    assert r.label == "Choppy" and r.partial
