"""Turns market data into signals. Rules only: nothing here asks an AI for a trade idea.

One symbol's failure never stops a scan. No new signals while data is stale, Alpaca is down or
equity is unknown, and a setup runs live only after passing its backtest gate."""
import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine

from mytrader.backtest.runner import DAILY_WINDOW
from mytrader.config import Settings
from mytrader.db import Base
from mytrader.engine.guardrails import Guard, evaluate
from mytrader.engine.risk import plan_trade
from mytrader.engine.score import score
from mytrader.engine.setup_stats import PRACTICE_RULES, SetupStatsRow, is_live_allowed, load_stats
from mytrader.engine.indicators import opening_range
from mytrader.engine.setups import (
    RVOL_MAX_SESSIONS, SETUPS, base_candidate, build_context, first_trigger_bar, session_volume_curve,
)
from mytrader.engine.signals import Signal, SignalStore
from mytrader.models import Bar, Quote
from mytrader.portfolio.calendar import NY, is_market_open, xnys
from mytrader.providers.alpaca import BadRequest
from mytrader.providers.base import ProviderError

log = logging.getLogger(__name__)

INTRADAY = [s for s in SETUPS if not s.startswith("base")]
SWING = [s for s in SETUPS if s.startswith("base")]
LOSING_WINDOW = 30
MIN_RECENT = 10  # live results before comparing a setup with its backtest
CHUNK = 100
HISTORY_PER_SCAN = 15  # a cold start spreads its load instead of timing out
SYMBOL = re.compile(r"[A-Z0-9.\-]+")  # anything else, like ZYNE^, would fail a whole batch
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
        self._daily_memo: dict[str, list[Bar]] = {}
        self._daily_day: date | None = None
        self._caught_up = False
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
        return [s for s in setups if s not in paused and (is_live_allowed(self._db, s) or self._practice(s))]

    def _practice(self, setup: str) -> bool:
        return self._settings.signals.paper_mode and setup in PRACTICE_RULES

    @staticmethod
    def _meets_practice_rule(setup: str, ctx, score_: int) -> bool:
        min_gap, min_score = PRACTICE_RULES[setup]
        if not ctx.bars_1m or ctx.prior is None or not ctx.prior.close:
            return False
        gap = abs(ctx.bars_1m[0].open / ctx.prior.close - 1) * 100
        return gap >= min_gap and score_ >= min_score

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
        """Bars for as many symbols as possible. One refused symbol fails a whole batch, so a
        refused batch is halved; any other failure is an outage, and retrying would only add load."""
        if not symbols:
            return {}
        try:
            return await fetch(symbols, timeframe, start, end)
        except BadRequest:
            if len(symbols) == 1:
                log.warning("No bars for %s", symbols[0])
                return {}
        except ProviderError as exc:
            log.warning("Bars unavailable: %s", type(exc).__name__)
            return {}
        half = len(symbols) // 2
        return {**await self._fetch(fetch, symbols[:half], timeframe, start, end),
                **await self._fetch(fetch, symbols[half:], timeframe, start, end)}

    async def _daily_bars(self, symbols: list[str], now: datetime) -> dict[str, list[Bar]]:
        """Completed daily bars, read once a day per symbol."""
        today = now.astimezone(NY).date()
        if self._daily_day != today:
            self._daily_memo, self._daily_day = {}, today
        missing = [s for s in symbols if s not in self._daily_memo]
        for i in range(0, len(missing), CHUNK):
            chunk = missing[i: i + CHUNK]
            bars = await self._fetch(self._daily, chunk, "1Day", now - timedelta(days=DAILY_DAYS), now)
            for symbol in chunk:
                if bars.get(symbol):
                    self._daily_memo[symbol] = bars[symbol][-DAILY_WINDOW - 1:]
        return {s: self._daily_memo.get(s, []) for s in symbols}

    async def _volume_history(self, symbols: list[str], now: datetime) -> None:
        """Past sessions' volume curves on the live feed, loaded once a day per symbol."""
        today = now.astimezone(NY).date()
        if self._curves_day != today:
            self._curves, self._curves_day = {}, today
        missing = [s for s in symbols if s not in self._curves][:HISTORY_PER_SCAN]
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
            if recent:  # nothing arrived means try again next scan, not "no history" all day
                self._curves[symbol] = {d: session_volume_curve(days[d]) for d in recent}

    async def preload(self, symbols: list[str], now: datetime) -> None:
        """Warm the volume history before the open, a batch at a time."""
        for _ in range(0, len(symbols), HISTORY_PER_SCAN):
            await self._volume_history(symbols, now)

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
            scored = score(trigger, plan, ctx, self._regime.last, facts, spy, self._beating_backtest(name))
            if scored is None or scored.score < floor:
                continue
            if not is_live_allowed(self._db, name):  # here only by a Practice rule
                if not self._meets_practice_rule(name, ctx, scored.score):
                    continue
                plan = replace(plan, warnings=[*plan.warnings, "Unproven rule: Practice only"])
            signal = self._store.add(symbol, trigger, plan, scored, self._settings.signals.paper_mode)
            if signal is not None:
                self._open_symbols.add(symbol)
                made.append(signal)
                self._review(signal, ctx)
        return made

    def _beating_backtest(self, setup: str) -> bool:
        tested, recent = load_stats(self._db, setup), self._store.record(setup=setup)
        return tested is not None and recent.trades >= MIN_RECENT and recent.win_rate > tested.win_rate

    async def _catch_up(self, now: datetime) -> None:
        """Once per run: walk signals left open from earlier days through what the app missed."""
        if self._caught_up:
            return
        self._caught_up = True
        today = now.astimezone(NY).date()
        old = [s for s in self._store.open() if s.day < today]
        bars = await self._fetch(self._daily, sorted({s.symbol for s in old}), "1Day",
                                 min((s.created_at for s in old), default=now), now)
        for symbol_bars in bars.values():
            for bar in symbol_bars:
                self._store.resolve_daily(bar)

    async def finish_day(self, now: datetime) -> None:
        """After the close: apply the day's last bars, then end what the day ended."""
        symbols = sorted({s.symbol for s in self._store.open()})
        session_open = xnys().session_open(now.astimezone(NY).date().isoformat()).to_pydatetime()
        self.resolve_bars(await self._fetch(self._intraday, symbols, "1Min", session_open, now))
        self._store.expire(now)
        self._open_symbols = {s.symbol for s in self._store.open()}

    async def scan(self, now: datetime) -> list[Signal]:
        """One pass over in-play names: end what's over, then look for new signals."""
        self._store.expire(now)
        if not is_market_open(now):
            return []
        await self._catch_up(now)
        symbols = [s for s in dict.fromkeys([*self._scanner.in_play, *self._open_symbols]) if SYMBOL.fullmatch(s)]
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
        daily = await self._daily_bars(symbols, now)
        await self._volume_history(symbols, now)
        spy = await self._spy_change()
        made: list[Signal] = []
        for symbol in symbols:
            try:
                ctx = build_context(symbol, now, bars.get(symbol, []), daily.get(symbol, [])[-DAILY_WINDOW:],
                                    self._curves.get(symbol, {}))
                self._note(ctx)
                if self._scanner.eligible(symbol):
                    made += await self._evaluate(symbol, ctx, setups, equity, spy, floor)
            except Exception as exc:  # noqa: BLE001 - one symbol must not end the scan
                log.warning("Scan failed for %s: %s", symbol, type(exc).__name__)
        await self._alert(made, guard)
        return made

    async def chart_candles(self, symbol: str, span: str, now: datetime) -> list[Bar]:
        """Candles for the trade chart. 1D is the latest session in 5-minute bars, 5D the last five
        sessions in 15-minute bars, and 1M, 6M and 1Y are daily."""
        if span in ("1D", "5D"):
            frame, sessions, back = ("5Min", 1, 6) if span == "1D" else ("15Min", 5, 10)
            bars = (await self._fetch(self._intraday, [symbol], frame, now - timedelta(days=back), now)).get(symbol, [])
            days = sorted({b.ts.astimezone(NY).date() for b in bars})[-sessions:]
            return [b for b in bars if b.ts.astimezone(NY).date() in days]
        length = {"1M": 35, "6M": 190, "1Y": 370}.get(span, 35)
        bars = (await self._fetch(self._daily, [symbol], "1Day", now - timedelta(days=length), now)).get(symbol, [])
        return bars

    async def bars_since(self, symbols: list[str], start: datetime, now: datetime) -> dict[str, list[Bar]]:
        """Real minute bars for following practice trades."""
        return await self._fetch(self._intraday, symbols, "1Min", start, now)

    async def live_check(self, symbol: str, now: datetime) -> dict:
        """Where one stock stands against each day-trade rule right now, from live bars. Works for
        any ticker; it records nothing and raises no alert."""
        if not is_market_open(now):
            return {"state": "closed", "message": "The market is closed. Live checks run from 9:30 to 4:00 New York time."}
        day = now.astimezone(NY).date()
        session_open = xnys().session_open(day.isoformat()).to_pydatetime()
        bars = (await self._fetch(self._intraday, [symbol], "1Min", session_open, now)).get(symbol, [])
        if not bars:
            return {"state": "no_data", "message": "No live bars for this ticker yet."}
        daily = (await self._daily_bars([symbol], now)).get(symbol, [])
        await self._volume_history([symbol], now)
        ctx = build_context(symbol, now, bars, daily[-DAILY_WINDOW:], self._curves.get(symbol, {}))
        if not ctx.bars_1m:
            return {"state": "no_data", "message": "No finished minute bars yet today."}
        price = ctx.bars_1m[-1].close
        rng = opening_range(ctx.bars_1m, 15)
        gap = (ctx.bars_1m[0].open / ctx.prior.close - 1) * 100 if ctx.prior and ctx.prior.close else None
        facts = await self._facts.get(symbol)
        equity = self._equity() or Decimal("100000")
        rows = []
        for name in INTRADAY:
            fired = first_trigger_bar(name, ctx)
            trigger = SETUPS[name](ctx)
            usable = name in self._usable([name])
            plan = None
            if fired is not None:
                t = trigger or SETUPS[name](replace(ctx, bars_1m=ctx.bars_1m[: fired + 1], now=ctx.bars_1m[fired].ts + timedelta(minutes=1)))
                p = plan_trade(t, ctx, equity, facts, self._settings) if t else None
                if p is not None:
                    plan = {"entry_low": p.entry_low, "entry_high": p.entry_high, "stop": p.stop, "target": p.target,
                            "reward_risk": p.reward_risk}
            rows.append({
                "setup": name, "side": "long" if name.endswith("long") else "short",
                "status": "firing" if trigger is not None else "fired_earlier" if fired is not None else "not_met",
                "allowed": usable, "plan": plan,
            })
        live = [r for r in rows if r["status"] == "firing" and r["allowed"]]
        if live:
            verdict = f"{len(live)} rule(s) firing now that you are allowed to act on."
        elif any(r["status"] != "not_met" for r in rows):
            verdict = "A rule has fired, but it is either unproven (Trade now ignores it) or no longer fresh. Don't chase."
        else:
            verdict = "No day-trade rule is met right now. Nothing to act on."
        return {
            "state": "ok", "price": price, "vwap": ctx.vwap, "rvol": ctx.rvol, "gap_pct": gap,
            "range_high": rng[0] if rng else None, "range_low": rng[1] if rng else None,
            "as_of": ctx.bars_1m[-1].ts, "rules": rows, "verdict": verdict,
            "caution": "None of the day-trade rules has passed its backtest, so none is proven. Treat this as a status check, not advice.",
        }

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
        spy = await self._spy_change()
        made: list[Signal] = []
        for i in range(0, len(symbols), CHUNK):  # a chunk at a time: only one in memory
            chunk = symbols[i: i + CHUNK]
            daily = await self._fetch(self._daily, chunk, "1Day", now - timedelta(days=DAILY_DAYS), now)
            for symbol in chunk:
                window = daily.get(symbol, [])[-DAILY_WINDOW:]
                if not (base_candidate(window, "long") or base_candidate(window, "short")):
                    continue
                try:
                    ctx = build_context(symbol, now, [], window, {})
                    made += await self._evaluate(symbol, ctx, setups, equity, spy)
                except Exception as exc:  # noqa: BLE001 - one symbol must not end the scan
                    log.warning("Swing scan failed for %s: %s", symbol, type(exc).__name__)
        await self._alert(made, None)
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
