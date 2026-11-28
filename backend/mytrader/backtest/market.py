"""The market as it stood at a past moment, read the same way as the live regime.

VIX and sector breadth aren't in the bar cache, so a past reading can't be blocked by a high VIX.
Reads only bars finished by that moment."""
from bisect import bisect_right
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal

from mytrader.engine.indicators import NY, sma
from mytrader.engine.regime import INDEXES, IndexState, Regime, classify
from mytrader.engine.setups import cumulative_vwaps
from mytrader.models import Bar
from mytrader.portfolio.calendar import session_close

MINUTE = timedelta(minutes=1)


def _ny_date(bar: Bar) -> date:
    return bar.ts.astimezone(NY).date()


class _Session:
    """One index's minutes for one day, searchable by the time each bar ended."""

    def __init__(self, bars: list[Bar]) -> None:
        self.ends = [b.ts + MINUTE for b in bars]
        self.closes = [b.close for b in bars]
        self.vwaps = cumulative_vwaps(bars)


class HistoricalMarket:
    def __init__(self, daily: Mapping[str, list[Bar]], minutes: Mapping[str, list[Bar]] | None = None) -> None:
        self._daily = {s: sorted(bars, key=lambda b: b.ts) for s, bars in daily.items()}
        self._dates = {s: [_ny_date(b) for b in bars] for s, bars in self._daily.items()}
        self._sessions: dict[tuple[str, date], _Session] = {}
        for symbol, bars in (minutes or {}).items():
            days: dict[date, list[Bar]] = {}
            for bar in sorted(bars, key=lambda b: b.ts):
                days.setdefault(_ny_date(bar), []).append(bar)
            for day, session in days.items():
                self._sessions[symbol, day] = _Session(session)

    def _state(self, symbol: str, now: datetime) -> tuple[IndexState, Decimal | None] | None:
        """The index now, and its close before today."""
        if symbol not in self._daily:
            return None
        day = now.astimezone(NY).date()
        close_time = session_close(day)
        dates = self._dates[symbol]
        before = bisect_right(dates, day - timedelta(days=1))
        known = bisect_right(dates, day) if close_time is not None and now >= close_time else before
        closes = [b.close for b in self._daily[symbol][:known]]
        session = self._sessions.get((symbol, day))
        seen = bisect_right(session.ends, now) if session else 0
        if seen:
            price, vwap = session.closes[seen - 1], session.vwaps[seen - 1]
        elif closes:
            price, vwap = closes[-1], None
        else:
            return None
        prior = self._daily[symbol][before - 1].close if before else None
        return IndexState(symbol, price, vwap, sma(closes, 20), sma(closes, 50)), prior

    def __call__(self, now: datetime) -> tuple[Regime | None, Decimal | None]:
        """The regime and SPY's change today in percent; (None, None) with no index data."""
        states = [self._state(symbol, now) for symbol in INDEXES]
        if any(s is None for s in states):
            return None, None
        (spy, prior), (qqq, _) = states
        return classify(spy, qqq, None, None), (spy.price / prior - 1) * 100 if prior else None
