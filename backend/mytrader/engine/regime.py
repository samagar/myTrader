"""Market regime: SPY and QQQ against VWAP and the 20/50-day averages, plus VIX and sector breadth.

Phase 1 limits: breadth is the count of the 11 sector SPDRs above prior close (true advance/decline
needs the Phase 2 universe); economic-event windows arrive with the calendar in Phase 3.
"""
from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from mytrader.config import Settings
from mytrader.engine.indicators import session_vwap, sma
from mytrader.models import Bar, Quote
from mytrader.portfolio.calendar import xnys
from mytrader.providers.base import BarProvider, ProviderError, QuoteProvider
from mytrader.providers.status import StatusRegistry

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
SECTORS = ["XLK", "XLF", "XLV", "XLE", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC"]
INDEXES = ["SPY", "QQQ"]
VIX_HIGH = Decimal(25)
DAILY_LOOKBACK_DAYS = 80

Label = Literal["Trend up", "Trend down", "Choppy"]


@dataclass(frozen=True)
class IndexState:
    symbol: str
    price: Decimal
    vwap: Decimal | None
    sma20: Decimal | None
    sma50: Decimal | None


@dataclass(frozen=True)
class Regime:
    label: Label
    reasons: list[str]
    vix: Decimal | None
    vix_change: Decimal | None
    sectors_up: int | None
    leaders: list[str]
    laggards: list[str]
    partial: bool


def _levels(s: IndexState) -> list[Decimal]:
    return [x for x in (s.vwap, s.sma20, s.sma50) if x is not None]


def classify(
    spy: IndexState, qqq: IndexState, vix: Decimal | None, vix_change: Decimal | None
) -> Regime:
    partial = vix is None
    reasons: list[str] = []
    if vix is None:
        reasons.append("VIX unavailable")
    if any(s.sma20 is None or s.sma50 is None for s in (spy, qqq)):
        reasons.append("Moving average data is incomplete")
        return Regime("Choppy", reasons, vix, vix_change, None, [], [], True)

    both_up = all(s.price > x for s in (spy, qqq) for x in _levels(s))
    both_down = all(s.price < x for s in (spy, qqq) for x in _levels(s))
    after_hours = spy.vwap is None and qqq.vwap is None
    basis = "20 and 50-day averages" if after_hours else "VWAP and the 20 and 50-day averages"
    if both_up:
        if vix is not None and vix_change is not None and vix >= VIX_HIGH and vix_change > 0:
            reasons.append("VIX is high and rising, which blocks a trend up call")
            label: Label = "Choppy"
        else:
            reasons.append(f"SPY and QQQ are both above {basis}")
            label = "Trend up"
    elif both_down:
        reasons.append(f"SPY and QQQ are both below {basis}")
        label = "Trend down"
    else:
        reasons.append("SPY and QQQ are not aligned against their VWAP and averages")
        label = "Choppy"
    return Regime(label, reasons, vix, vix_change, None, [], [], partial)


def _pct(q: Quote) -> Decimal:
    return (q.price - q.prior_close) / q.prior_close * 100 if q.prior_close else Decimal(0)


class RegimeService:
    def __init__(
        self,
        bars: BarProvider,
        quotes: QuoteProvider,
        yahoo,
        status: StatusRegistry,
        settings: Settings,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._bars, self._quotes, self._yahoo = bars, quotes, yahoo
        self._status, self._settings = status, settings
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.last: Regime | None = None

    async def refresh(self) -> Regime:
        try:
            regime = await self._build()
        except ProviderError as exc:
            self._status.failed("alpaca", exc)
            regime = self._degraded()
        self.last = regime
        return regime

    def _degraded(self) -> Regime:
        reason = "Market data is unavailable"
        if self.last is None:
            return Regime("Choppy", [reason], None, None, None, [], [], True)
        return dataclasses.replace(
            self.last, reasons=[*self.last.reasons, f"{reason}; showing the last reading"],
            partial=True,
        )

    async def _build(self) -> Regime:
        now = self._clock()
        today = now.astimezone(NY).date()
        cal = xnys()
        in_session, before_close = False, False
        open_ts = None
        if cal.is_session(today):
            open_ts = cal.session_open(today).to_pydatetime()
            close_ts = cal.session_close(today).to_pydatetime()
            in_session = open_ts <= now < close_ts
            before_close = now < close_ts

        minute: dict[str, list[Bar]] = {}
        if in_session:
            minute = await self._bars.get_bars(INDEXES, "1Min", open_ts, now)
        daily = await self._bars.get_bars(
            INDEXES, "1Day", now - timedelta(days=DAILY_LOOKBACK_DAYS), now
        )
        quotes = await self._quotes.get_quotes([*INDEXES, *SECTORS])
        self._status.ok("alpaca")

        vix, vix_change = await self._vix()

        states: list[IndexState] = []
        for sym in INDEXES:
            q = quotes.get(sym)
            if q is None:
                return Regime("Choppy", ["Index quote is unavailable"], vix, vix_change,
                              None, [], [], True)
            closes = [
                b.close for b in daily.get(sym, [])
                if not (before_close and b.ts.astimezone(NY).date() >= today)
            ]
            vwap = session_vwap(minute.get(sym, [])) if in_session else None
            states.append(IndexState(sym, q.price, vwap, sma(closes, 20), sma(closes, 50)))

        r = classify(states[0], states[1], vix, vix_change)
        partial = r.partial or (in_session and any(s.vwap is None for s in states))
        reasons = list(r.reasons)
        if in_session and any(s.vwap is None for s in states):
            reasons.append("VWAP is unavailable")

        sector_q = [quotes[s] for s in SECTORS if s in quotes]
        ranked = sorted(sector_q, key=lambda q: (-_pct(q), q.symbol))
        leaders = [q.symbol for q in ranked[:3]]
        laggards = [q.symbol for q in reversed(ranked[-3:])] if len(ranked) > 3 else []
        sectors_up: int | None = None
        if len(sector_q) == len(SECTORS):
            sectors_up = sum(1 for q in sector_q if q.price > q.prior_close)
        else:
            partial = True
            reasons.append("Sector data is incomplete")
        return dataclasses.replace(
            r, reasons=reasons, sectors_up=sectors_up, leaders=leaders, laggards=laggards,
            partial=partial,
        )

    async def _vix(self) -> tuple[Decimal | None, Decimal | None]:
        try:
            res = await self._yahoo.get_vix()
        except Exception as exc:  # noqa: BLE001 - provider contract says None, be safe anyway
            res = None
            log.warning("VIX provider raised %s", type(exc).__name__)
        if res is None:
            self._status.failed("yahoo", ProviderError("VIX unavailable from Yahoo"))
            return None, None
        self._status.ok("yahoo")
        return res
