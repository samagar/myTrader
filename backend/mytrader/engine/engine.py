"""Turns market data into signals. Rules only: nothing here asks an AI for a trade idea.

One symbol's failure never stops a scan. No new signals while data is stale, Alpaca is down or
equity is unknown, and a setup runs live only after passing its backtest gate."""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine

from mytrader.backtest.runner import DAILY_WINDOW
from mytrader.config import Settings
from mytrader.db import Base
from mytrader.engine.guardrails import Guard, evaluate
from mytrader.engine.risk import plan_trade
from mytrader.engine.score import score
from mytrader.engine.setup_stats import SetupStatsRow, is_live_allowed
from mytrader.engine.setups import RVOL_MAX_SESSIONS, SETUPS, base_candidate, build_context, session_volume_curve
from mytrader.engine.signals import Signal, SignalStore
from mytrader.models import Bar, Quote
from mytrader.portfolio.calendar import NY, is_market_open, xnys
from mytrader.providers.base import ProviderError

log = logging.getLogger(__name__)

INTRADAY = [s for s in SETUPS if not s.startswith("base")]
SWING = [s for s in SETUPS if s.startswith("base")]
LOSING_WINDOW = 30
HISTORY_DAYS = 35
DAILY_DAYS = 130
Fetch = Callable[[list[str], str, datetime, datetime], Awaitable[dict[str, list[Bar]]]]


class SignalEngine:
    def __init__(
        self,
        store: SignalStore,
        scanner,
        portfolio,
        regime,
        status,
        intraday: Fetch,
        daily: Fetch,
        history: Fetch,
        facts,
        quotes,
        settings: Settings,
        db: Engine,
        clock: Callable[[], datetime],
        goals: Callable[[], object] | None = None,
        notify: Callable[[Signal], Awaitable[None]] | None = None,
        opinion=None,
    ) -> None:
        self._store, self._scanner, self._portfolio = store, scanner, portfolio
        self._regime, self._status = regime, status
        self._intraday, self._daily, self._history = intraday, daily, history
        self._facts, self._quotes, self._settings = facts, quotes, settings
        self._db, self._clock = db, clock
        self._goals, self._notify, self._opinion = goals, notify, opinion
        self._reviews: set[asyncio.Task] = set()
        self.stats: dict[str, dict] = {}  # latest change and rvol per in-play symbol
        self._bars: dict[str, list[Bar]] = {}
        Base.metadata.create_all(db, tables=[SetupStatsRow.__table__])
        self._curves: dict[str, dict[date, dict[int, int]]] = {}
        self._curves_day: date | None = None
        self._open_symbols: set[str] = {s.symbol for s in store.open()}

    # --- gates ----------------------------------------------------------------------------
    def paused_setups(self) -> list[str]:
        """Setups whose last 30 resolved signals lost money."""
        paused = []
        for setup in SETUPS:
            record = self._store.record(setup=setup, last=LOSING_WINDOW)
            if record.trades >= LOSING_WINDOW and record.expectancy_r < 0:
                paused.append(setup)
        return paused

    def _usable(self, setups: list[str]) -> list[str]:
        paused = set(self.paused_setups())
        return [s for s in setups if s not in paused and is_live_allowed(self._db, s)]

    def guard(self, now: datetime) -> Guard | None:
        return None if self._goals is None else evaluate(self._goals(), self._store, now, self._settings)

    def _equity(self) -> Decimal | None:
        view = self._portfolio.view()
        alpaca = self._status.snapshot().get("alpaca")
        if view.is_stale or alpaca is None or alpaca.state != "live":
            return None
        return view.equity

    # --- data -----------------------------------------------------------------------------
    async def _fetch(self, fetch: Fetch, symbols: list[str], timeframe: str, start, end) -> dict[str, list[Bar]]:
        """Bars for as many symbols as possible: a refused batch is retried one at a time."""
        try:
            return await fetch(symbols, timeframe, start, end)
        except ProviderError:
            if len(symbols) == 1:
                log.warning("No bars for %s", symbols[0])
                return {}
        out: dict[str, list[Bar]] = {}
        for symbol in symbols:
            out.update(await self._fetch(fetch, [symbol], timeframe, start, end))
        return out

    async def _volume_history(self, symbols: list[str], now: datetime) -> None:
        """Past sessions' volume curves on the live feed, loaded once a day per symbol."""
        today = now.astimezone(NY).date()
        if self._curves_day != today:
            self._curves, self._curves_day = {}, today
        missing = [s for s in symbols if s not in self._curves]
        if not missing:
            return
        session = xnys().date_to_session(today.isoformat(), direction="previous")
        end = xnys().session_open(session).to_pydatetime()
        bars = await self._fetch(self._history, missing, "1Min", now - timedelta(days=HISTORY_DAYS), end)
        for symbol in missing:
            days: dict[date, list[Bar]] = {}
            for bar in bars.get(symbol, []):
                days.setdefault(bar.ts.astimezone(NY).date(), []).append(bar)
            recent = sorted(d for d in days if d < today)[-RVOL_MAX_SESSIONS:]
            self._curves[symbol] = {d: session_volume_curve(days[d]) for d in recent}

    async def _spy_change(self) -> Decimal | None:
        try:
            q = (await self._quotes.get_quotes(["SPY"])).get("SPY")
        except ProviderError:
            return None
        return (q.price / q.prior_close - 1) * 100 if q and q.prior_close else None

    # --- signals --------------------------------------------------------------------------
    async def _evaluate(self, symbol: str, ctx, setups: list[str], equity, spy, floor: int = 0) -> list[Signal]:
        made = []
        for name in setups:
            trigger = SETUPS[name](ctx)
            if trigger is None:
                continue
            facts = await self._facts.get(symbol)
            plan = plan_trade(trigger, ctx, equity, facts, self._settings)
            if plan is None:
                continue
            scored = score(trigger, plan, ctx, self._regime.last, facts, spy)
            if scored is None or scored.score < floor:
                continue
            signal = self._store.add(symbol, trigger, plan, scored, self._settings.signals.paper_mode)
            if signal is not None:
                self._open_symbols.add(symbol)
                made.append(signal)
                self._review(signal, ctx)
        return made

    async def scan(self, now: datetime) -> list[Signal]:
        """One pass over in-play names: end what's over, then look for new signals."""
        self._store.expire(now)
        if not is_market_open(now):
            return []
        symbols = list(dict.fromkeys([*self._scanner.in_play, *self._open_symbols]))
        if not symbols:
            return []
        day = now.astimezone(NY).date()
        session_open = xnys().session_open(day.isoformat()).to_pydatetime()
        bars = await self._fetch(self._intraday, symbols, "1Min", session_open, now)
        self._bars = bars
        self.resolve_bars(bars)
        equity, setups = self._equity(), self._usable(INTRADAY)
        guard = self.guard(now)
        if equity is None or not setups or (guard is not None and guard.state == "paused"):
            return []
        floor = self._settings.signals.a_plus_score if guard is not None and guard.state == "a_plus_only" else 0
        daily = await self._fetch(self._daily, symbols, "1Day", now - timedelta(days=DAILY_DAYS), now)
        await self._volume_history(symbols, now)
        spy = await self._spy_change()
        made: list[Signal] = []
        for symbol in symbols:
            try:
                ctx = build_context(symbol, now, bars.get(symbol, []), daily.get(symbol, [])[-DAILY_WINDOW:],
                                    self._curves.get(symbol, {}))
                self._note(ctx)
                made += await self._evaluate(symbol, ctx, setups, equity, spy, floor)
            except Exception as exc:  # noqa: BLE001 - one symbol must not end the scan
                log.warning("Scan failed for %s: %s", symbol, type(exc).__name__)
        await self._alert(made, guard)
        return made

    async def _alert(self, made: list[Signal], guard: Guard | None) -> None:
        """Phone alerts only when the loss limit can be checked."""
        if self._notify is None or (guard is not None and guard.state == "unknown"):
            return
        for signal in made:
            if signal.score >= self._settings.signals.alert_score:
                await self._notify(signal)

    async def scan_swing(self, symbols: list[str], now: datetime) -> list[Signal]:
        """After the close: bases that broke today, on completed daily bars."""
        equity, setups = self._equity_after_close(), self._usable(SWING)
        if equity is None or not setups:
            return []
        daily = await self._fetch(self._daily, symbols, "1Day", now - timedelta(days=DAILY_DAYS), now)
        made: list[Signal] = []
        for symbol in symbols:
            window = daily.get(symbol, [])[-DAILY_WINDOW:]
            if not (base_candidate(window, "long") or base_candidate(window, "short")):
                continue
            try:
                ctx = build_context(symbol, now, [], window, {})
                made += await self._evaluate(symbol, ctx, setups, equity, None)
            except Exception as exc:  # noqa: BLE001 - one symbol must not end the scan
                log.warning("Swing scan failed for %s: %s", symbol, type(exc).__name__)
        return made

    def _equity_after_close(self) -> Decimal | None:
        return self._portfolio.view().equity

    def _note(self, ctx) -> None:
        change = None
        if ctx.bars_1m and ctx.prior is not None and ctx.prior.close:
            change = (ctx.bars_1m[-1].close / ctx.prior.close - 1) * 100
        self.stats[ctx.symbol] = {"change_pct": change, "rvol": ctx.rvol}

    async def chart_bars(self, signal: Signal, now: datetime) -> list[Bar]:
        """Today's minutes for an intraday signal, recent days for a swing one."""
        if signal.style == "intraday":
            return self._bars.get(signal.symbol, [])
        bars = await self._fetch(self._daily, [signal.symbol], "1Day", now - timedelta(days=DAILY_DAYS), now)
        return bars.get(signal.symbol, [])

    def _review(self, signal: Signal, ctx) -> None:
        """Ask for a second opinion beside the scan, so a slow answer can't delay it."""
        if self._opinion is None or signal.score < self._settings.signals.opinion_score:
            return
        regime = self._regime.last
        context = {"rvol": ctx.rvol, "atr": ctx.atr, "vwap": ctx.vwap,
                   "regime": regime.label if regime else None}
        task = asyncio.create_task(self._opinion.review(signal, context))
        self._reviews.add(task)
        task.add_done_callback(self._reviews.discard)

    async def stop(self) -> None:
        tasks = list(self._reviews)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # --- lifecycle ------------------------------------------------------------------------
    def resolve_bars(self, bars: dict[str, list[Bar]]) -> None:
        """Replay bars since each open signal began, so a restart can't miss a stop."""
        for signal in self._store.open():
            for bar in bars.get(signal.symbol, []):
                if bar.ts + timedelta(minutes=1) > signal.created_at:
                    self._store.resolve_bar(bar)
        self._open_symbols = {s.symbol for s in self._store.open()}

    def on_tick(self, quote: Quote) -> bool:
        """True if the symbol has an open signal, so the tick was applied."""
        if quote.symbol not in self._open_symbols:
            return False
        self._store.resolve_tick(quote.symbol, quote.price, quote.ts)
        self._open_symbols = {s.symbol for s in self._store.open()}
        return True
