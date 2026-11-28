"""Wires the services together and owns what they share: the job lock, the auth pause and the
live updates. The demo and real apps differ only in what is passed to the constructor."""
import asyncio
import logging
import tempfile
import time
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, select

from mytrader import config
from mytrader.ai.ledger import AiLedger
from mytrader.alerts.channels import DesktopChannel, LogChannel, NtfyChannel
from mytrader.alerts.dispatcher import AlertDispatcher
from mytrader.alerts.rules import AlertMonitor
from mytrader.api.serialize import to_json
from mytrader.api.ws import Hub
from mytrader.config import (
    REPO_ROOT,
    Settings,
    apply_patch,
    load_settings,
    save_patch,
    validate_patch,
)
from mytrader.db import Base, make_engine, session_scope
from mytrader.engine.regime import RegimeService
from mytrader.models import Bar, Quote
from mytrader.portfolio.calendar import NY, is_market_open, sessions_between, xnys
from mytrader.portfolio.goals import GoalsView, compute_goals, from_rows
from mytrader.portfolio.real_trades import RealTrades
from mytrader.portfolio.service import PortfolioService
from mytrader.portfolio.stream import QuoteStream, Throttle
from mytrader.portfolio.tables import DailyPnl
from anthropic import AsyncAnthropic

from mytrader.ai.chat import Chat
from mytrader.ai.opinion import SecondOpinion
from mytrader.engine.bar_cache import BarCache
from mytrader.engine.guardrails import Guard, evaluate
from mytrader.engine.setup_stats import PRACTICE_RULES, SetupStatsRow, is_live_allowed, load_stats
from mytrader.engine.setups import SETUPS
from mytrader.engine.engine import SignalEngine
from mytrader.engine.scanner import Scanner
from mytrader.engine.demo_signals import DEMO_IN_PLAY, demo_bars, seed_demo_signals
from mytrader.engine.signals import Signal, SignalStore
from mytrader.engine.universe import Universe, refresh_universe
from mytrader.engine.morning import MorningService
from mytrader.portfolio.accounts import AccountBook
from mytrader.engine.calendar import Calendar
from mytrader.engine.general_news import GeneralNews
from mytrader.engine.news import NewsFeed
from mytrader.engine.learning import LearningLog
from mytrader.engine.autopilot import Autopilot
from mytrader.providers.base import ProviderError
from mytrader.portfolio.equity_log import EquityLog
from mytrader.providers.history import MarketHistory
from mytrader.engine.autopilot_strategy import CustomStrategies, RunBook, StrategyBook
from mytrader.engine.strategy_review import StrategyReviewer
from mytrader.engine.strategy_feedback import FeedbackBook, attach_review
from mytrader.engine.autopilot_rules import RuleBook
from mytrader.engine.longterm import LongTermScreen
from mytrader.engine.postmortem import PostMortem
from mytrader.portfolio.paper import AutoAccount, AutoTrade, PaperBook
from mytrader.engine.news_store import NewsStore
from mytrader.engine.watchlist import Watchlist
from mytrader.providers.alpaca_assets import AlpacaAssets
from mytrader.providers.yahoo_facts import YahooFacts
from mytrader.providers.alpaca import AlpacaProvider
from mytrader.providers.demo import DemoMarket, demo_accounts, demo_positions
from mytrader.providers.fake import FakePortfolioProvider
from mytrader.providers.robinhood_auth import LOGIN_COMMAND, background_session
from mytrader.providers.robinhood_mcp import RobinhoodMcpProvider
from mytrader.providers.status import StatusRegistry
from mytrader.providers.yahoo import YahooProvider
from mytrader.scheduler import Scheduler

log = logging.getLogger(__name__)

BROADCAST_EVERY = 1.0  # seconds; ticks arrive far faster than a screen needs them
STARTUP_WAIT = 2.0  # seconds to hold startup for the first numbers; a slow source does not block
HISTORY_DAYS = 45  # covers the current month and a week that began in the one before
STATE_KINDS = ("portfolio", "goals", "regime", "status", "signals", "guard", "in_play")
DEMO_DAY_PCTS = ("0.8", "-0.3", "1.4", "0.5", "-0.6", "2.1", "0.2")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def database_url(url: str) -> str:
    """A relative SQLite path is under the repo, so the data does not depend on the cwd."""
    prefix = "sqlite:///"
    if url.startswith(prefix) and ":memory:" not in url:
        path = Path(url.removeprefix(prefix))
        if not path.is_absolute():
            return prefix + str(REPO_ROOT / path)
    return url


def demo_clock() -> Callable[[], datetime]:
    """Real seconds from an hour into the latest session, so the demo moves at any hour."""
    today = utc_now().astimezone(NY).date().isoformat()
    session = xnys().date_to_session(today, direction="previous")
    start = xnys().session_open(session).to_pydatetime() + timedelta(hours=1)
    began = utc_now()
    return lambda: start + (utc_now() - began)


class Container:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        portfolio_provider: Any,
        quote_provider: Any,
        bar_provider: Any,
        yahoo: Any,
        channels: Sequence,
        *,
        clock: Callable[[], datetime],
        config_path: Path,
        demo: bool = False,
        scanner: Callable[["Container"], Scanner] | None = None,
        signal_engine: Callable[["Container"], SignalEngine] | None = None,
        universe_job: Callable[["Container"], Callable[[], Awaitable[object]]] | None = None,
        morning: Callable[["Container"], MorningService] | None = None,
    ) -> None:
        self.settings = settings
        self.engine = engine
        self.portfolio_provider = portfolio_provider
        self.quote_provider = quote_provider
        self.yahoo = yahoo
        self.clock = clock
        self.config_path = config_path
        self.demo = demo
        self.status = StatusRegistry()
        self.portfolio = PortfolioService(
            engine, portfolio_provider, quote_provider, self.status, settings, clock
        )
        self.regime = RegimeService(bar_provider, quote_provider, yahoo, self.status, settings, clock)
        self.dispatcher = AlertDispatcher(channels, settings, clock)
        self.monitor = AlertMonitor(self.dispatcher)
        self.ledger = AiLedger(engine, settings, clock)
        self.hub = Hub()
        self.stream = QuoteStream(quote_provider, self.on_quote, self.status)
        self.throttle = Throttle(BROADCAST_EVERY, self._broadcast_prices)
        self.scheduler = Scheduler(self, clock)
        self.signals = SignalStore(engine, clock)
        Base.metadata.create_all(engine, tables=[SetupStatsRow.__table__])
        client = AsyncAnthropic(api_key=settings.anthropic_api_key) if settings.anthropic_api_key else None
        self.opinion = SecondOpinion(client, self.ledger, self.signals, settings)
        self.chat = Chat(client, self.ledger)
        self.watchlist = Watchlist(engine)
        self.accounts = AccountBook(engine, clock)
        self.real_trades = RealTrades(None if demo else getattr(self.portfolio._portfolio, "get_closed_trades", None), clock)
        self.news_store = NewsStore(engine)
        self.general_news = GeneralNews(clock)
        self.calendar = Calendar(clock)
        self.learning = LearningLog(engine, clock)
        self.paper = PaperBook(engine, clock, lambda: self.settings.signals.risk_per_trade_pct)
        self._universe_job = universe_job(self) if universe_job else None
        self.scanner = scanner(self) if scanner else None
        self.signal_engine = signal_engine(self) if signal_engine else None
        self.morning = morning(self) if morning else None
        self.harvest_cache: dict | None = None  # the last tax-loss harvesting result and when it was worked out
        self.autopilot_rules = RuleBook(engine, clock)
        self.strategies = StrategyBook(engine, clock)
        self.custom_strategies = CustomStrategies(engine, clock)
        self.strategy_reviewer = StrategyReviewer(client, self.ledger, self.autopilot_rules)
        self.feedback = FeedbackBook(engine, clock)
        self.autopilot = Autopilot(
            engine, PaperBook(engine, clock, lambda: self.autopilot._r()["risk_pct"], account=AutoAccount, trade=AutoTrade), client, self.ledger,
            ideas=lambda: self.morning.view() if self.morning else {}, prices=self._autopilot_prices,
            bars_since=self._autopilot_bars, notes=lambda: [n["text"] for n in self.learning.notes(8)],
            market=self._autopilot_market, clock=clock, learn=lambda t, sym, src: self.learning.add_note(t, sym, src),
            prior_closes=self._prior_closes, rules=self.autopilot_rules.values, strategy=self.strategies.for_day,
            feedback=self.feedback.texts,
            file_feedback=lambda strat, day, kind, text: self.feedback.add(strat, day, kind, text, "autopilot"),
            limits=self.practice_limits,
        )
        self.strategy_runs = RunBook(engine)
        # the same planner on the manual practice account, used only for "run now" (it keeps no day record)
        self.practice_runner = Autopilot(
            engine, self.paper, client, self.ledger,
            ideas=lambda: self.morning.view() if self.morning else {}, prices=self._autopilot_prices,
            bars_since=self._autopilot_bars, notes=lambda: [n["text"] for n in self.learning.notes(8)],
            market=self._autopilot_market, clock=clock, prior_closes=self._prior_closes,
            rules=self.autopilot_rules.values, strategy=self.strategies.for_day, feedback=self.feedback.texts,
            limits=self.practice_limits,
        )
        self.longterm = LongTermScreen()
        self.postmortem = PostMortem(
            books={"autopilot": lambda: self.autopilot.book.view({})["closed"], "practice": lambda: self.paper.view({})["closed"]},
            minute=self._autopilot_bars_range, daily=self._postmortem_daily,
            context=lambda book, i: self.autopilot.trade_context(i) if book == "autopilot" else {}, clock=clock,
            client=client, ledger=self.ledger, learn=lambda t, sym, src: self.learning.add_note(t, sym, src),
            rules=self.autopilot_rules, engine=engine,
            feedback=lambda day, advice: attach_review(self.feedback, self.strategies.for_day(date.fromisoformat(day)), day, advice),
        )
        self.equity_log = EquityLog(engine, clock)
        self.market_history = MarketHistory()
        self.auth_paused = False  # Robinhood needs a sign-in, so do not poll it
        self._job_lock = asyncio.Lock()  # sync and close_day must never overlap
        self._runner: asyncio.Task | None = None
        self._background: set[asyncio.Task] = set()  # syncs asked for outside the schedule
        self._day_cache: tuple[float, tuple[Decimal, Decimal] | None] | None = None

    @classmethod
    def demo(
        cls,
        settings: Settings | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        channels: Sequence | None = None,
        config_path: Path | None = None,
    ) -> "Container":
        """Sample data in a throwaway folder: the real database and config.yaml stay untouched."""
        settings = settings or load_settings(use_env_file=False)
        clock = clock or demo_clock()
        scratch = tempfile.TemporaryDirectory(prefix="mytrader-demo-")
        market = DemoMarket(clock)
        container = cls(
            settings,
            make_engine(f"sqlite:///{scratch.name}/demo.db"),
            FakePortfolioProvider(demo_accounts(clock()), demo_positions()),
            market,
            market,
            market,
            [LogChannel()] if channels is None else channels,
            clock=clock,
            config_path=config_path or Path(scratch.name) / "config.yaml",
            demo=True,
        )
        container._scratch = scratch  # removed with the container
        container._seed_demo_history()
        seed_demo_signals(container.signals, clock(), settings.signals.paper_mode)
        return container

    @classmethod
    def real(cls, settings: Settings, config_path: Path | None = None) -> "Container":
        alpaca = AlpacaProvider(
            settings.alpaca_api_key, settings.alpaca_api_secret, settings.market.history_feed
        )
        # Live scanning stays on one feed, so relative volume compares like with like.
        iex = AlpacaProvider(settings.alpaca_api_key, settings.alpaca_api_secret, "iex")
        daily_cache = BarCache(config.REPO_ROOT / "data" / "bars", alpaca)
        iex_cache = BarCache(config.REPO_ROOT / "data" / "bars_iex", iex)
        port = settings.robinhood.callback_port

        def make_scanner(c: "Container") -> Scanner:
            universe = Universe(c.engine)
            return Scanner(universe.load, alpaca, c.held_symbols, alpaca.get_movers, c.watchlist.symbols)

        def make_universe_job(c: "Container"):
            assets = AlpacaAssets(settings.alpaca_api_key, settings.alpaca_api_secret)
            return lambda: refresh_universe(Universe(c.engine), assets, daily_cache, c.settings, c.clock())

        def make_morning(c: "Container") -> MorningService:
            feed = NewsFeed(settings.alpaca_api_key, settings.alpaca_api_secret, c.clock,
                            on_fetch=lambda rows: c.news_store.save(rows, c.clock()))
            return MorningService(
                Universe(c.engine).load, daily_cache.get, feed, c.watchlist.symbols, c.held_symbols, c.clock,
                quotes=alpaca.get_quotes,
            )

        def make_engine_(c: "Container") -> SignalEngine:
            return SignalEngine(
                c.signals, c.scanner, c.portfolio, c.regime, c.status, iex.get_bars, daily_cache.get,
                iex_cache.get, YahooFacts(clock=c.clock), alpaca, c.settings, c.engine, c.clock,
                goals=c.goals_view, notify=c.monitor.signal, opinion=c.opinion,
            )

        return cls(
            settings,
            make_engine(database_url(settings.database_url)),
            RobinhoodMcpProvider(lambda: background_session(port)),
            alpaca,
            alpaca,
            YahooProvider(),
            [DesktopChannel(), NtfyChannel(settings.ntfy_topic)],
            clock=utc_now,
            config_path=config_path or config.DEFAULT_CONFIG_PATH,
            scanner=make_scanner,
            signal_engine=make_engine_,
            universe_job=make_universe_job,
            morning=make_morning,
        )

    def _seed_demo_history(self) -> None:
        today = self._today()
        first = min(today.replace(day=1), today - timedelta(days=today.weekday()))
        equity = demo_accounts(self.clock())[0].equity
        with session_scope(self.engine) as session:
            for index, day in enumerate(sessions_between(first, today - timedelta(days=1))):
                pct = Decimal(DEMO_DAY_PCTS[index % len(DEMO_DAY_PCTS)])
                session.add(DailyPnl(
                    day=day, pnl=equity * pct / 100, pct=pct, equity_start=equity, complete=True
                ))

    # --- lifecycle ------------------------------------------------------------------------

    async def start(self) -> None:
        if self.morning is not None:
            self.morning.view()  # starts the first build, so the list is ready when the page opens
        self._runner = asyncio.create_task(self.scheduler.run())
        with suppress(TimeoutError):
            await asyncio.wait_for(self.scheduler.primed.wait(), STARTUP_WAIT)

    async def stop(self) -> None:
        runner, self._runner = self._runner, None
        if runner is not None:
            runner.cancel()
            with suppress(asyncio.CancelledError):
                await runner
        background = list(self._background)
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        self.throttle.cancel()
        await self.stream.stop()
        if self.signal_engine is not None:
            await self.signal_engine.stop()

    # --- jobs -----------------------------------------------------------------------------

    async def tick(self) -> bool:
        """One portfolio sync, then alerts and live updates. True if the sync read its sources."""
        return await self._sync()

    async def close_session(self, day: date) -> bool:
        """End the day's signals, then a sync and close_day under the same lock. No good sync, no
        close: the next session's first sync catches the day up."""
        if self.signal_engine is not None:
            await self.signal_engine.finish_day(self.clock())
            await self.publish("signals")
        return await self._sync(lambda: self.portfolio.close_day(day))

    async def _sync(self, then: Callable[[], None] | None = None) -> bool:
        if self.auth_paused:
            self.monitor.sync_failed()
            await self.monitor.auth_expired()  # sends only if earlier delivery failed
            return False
        ok = False
        try:
            async with self._job_lock:
                await self.portfolio.sync()
                if self.portfolio.last_sync_ok and then is not None:
                    then()
                ok = self.portfolio.last_sync_ok
        finally:  # not except: a job timeout arrives as CancelledError, which must carry on
            if not ok:
                self.monitor.sync_failed()
        await self._after_sync(ok)
        return ok

    async def _after_sync(self, ok: bool) -> None:
        robinhood = self.status.snapshot().get("robinhood")
        if robinhood is not None and robinhood.state == "reauth":
            self.auth_paused = True
            await self.monitor.auth_expired()
        elif robinhood is not None and robinhood.state == "live":
            self.monitor.auth_ok()
        if ok:
            view = self.portfolio.view()
            if view.equity is not None and is_market_open(self.clock()):
                self.equity_log.record(view.equity)
            self.accounts.record(self.portfolio.last_accounts, self.portfolio.last_realized_by_account)
            self._start_backfill()
            await self.monitor.evaluate(self.goals_view(), self._today())
        await self.publish("portfolio", "goals", "status", "guard")

    def _start_backfill(self) -> None:
        fetch = getattr(self.portfolio._portfolio, "get_realized_by_account", None)
        if fetch is None or self.accounts._backfilled or self.demo:
            return
        ids = [a.account_id for a in self.portfolio.last_accounts]
        task = asyncio.create_task(self.accounts.backfill(ids, lambda d: fetch(d)))
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def refresh_regime(self) -> None:
        await self.regime.refresh()
        await self.publish("regime", "status")

    def held_symbols(self) -> list[str]:
        return [p.symbol for p in self.portfolio.view().positions]

    async def follow_holdings(self) -> None:
        extra = self.scanner.live_set() if self.scanner else []
        await self.stream.ensure([*self.held_symbols(), *extra])

    async def scan(self) -> None:
        if self.signal_engine is not None:
            await self.signal_engine.scan(self.clock())
            await self.publish("signals", "guard", "in_play")

    async def movers(self) -> None:
        if self.scanner is not None:
            await self.scanner.movers()

    async def _autopilot_prices(self, symbols: list[str]) -> dict:
        try:
            return {s: q.price for s, q in (await self.quote_provider.get_quotes(symbols)).items()} if symbols else {}
        except ProviderError:
            return {}

    async def _autopilot_bars(self, symbols: list[str], start: datetime, now: datetime) -> dict:
        return await self.signal_engine.bars_since(symbols, start, now) if self.signal_engine else {}

    async def _prior_closes(self, symbols: list[str]) -> dict:
        """The last completed close before today, for the gap rules."""
        now = self.clock()
        today = now.astimezone(NY).date()
        daily = await self._postmortem_daily(symbols, now)
        out = {}
        for sym, bars in daily.items():
            before = [b for b in bars if b.ts.astimezone(NY).date() < today]
            if before:
                out[sym] = before[-1].close
        return out

    async def _autopilot_bars_range(self, symbols: list[str], start: datetime, end: datetime) -> dict:
        return await self.signal_engine.bars_since(symbols, start, end) if self.signal_engine else {}

    async def _postmortem_daily(self, symbols: list[str], now: datetime) -> dict:
        return await self.signal_engine._daily_bars(symbols, now) if self.signal_engine else {}

    def _autopilot_market(self) -> dict:
        r = self.regime.last
        return {"regime": r.label, "reasons": r.reasons[:3], "vix": r.vix, "vix_change_pct": r.vix_change,
                "sectors_up": r.sectors_up, "leaders": r.leaders, "laggards": r.laggards} if r else {}

    async def autopilot_job(self) -> None:
        await self.autopilot.tick()

    async def premarket(self) -> None:
        if self.scanner is not None:
            await self.ensure_universe()
            gappers = await self.scanner.premarket()
            await self.signal_engine.preload(gappers[:30], self.clock())
            await self.publish("in_play")

    async def ensure_universe(self) -> None:
        """Without a universe nothing can signal, so build one on the first run."""
        if self._universe_job is not None and not Universe(self.engine).load():
            await self._universe_job()

    async def nightly(self) -> None:
        """Swing signals on today's completed bars, and tomorrow's watch list."""
        if self.signal_engine is not None:
            if self._universe_job is not None:
                await self._universe_job()
            members = Universe(self.engine).load()
            made = await self.signal_engine.scan_swing([m.symbol for m in members], self.clock())
            self.scanner.watch([s.symbol for s in made])
            await self.publish("signals")

    async def stop_stream(self) -> None:
        await self.stream.stop()

    def reconnect(self) -> str:
        """Let the next sync try Robinhood again. Signing in is the user's step, in a terminal;
        the server never opens a browser. The alert stays spent until Robinhood answers, so
        pressing this before the sign-in finishes does not alert twice."""
        self.auth_paused = False
        return LOGIN_COMMAND

    def sync_soon(self) -> None:
        """One sync in the background, under the job lock, so the caller need not wait for it.
        The schedule does not sync while the market is closed; this runs at any hour."""
        task = asyncio.create_task(self.scheduler.sync_now())
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    def update_settings(self, patch: Any) -> None:
        """Validate, save, then apply: a change that cannot be saved does not take effect."""
        sections = validate_patch(self.settings, patch)
        save_patch(self.config_path, sections, patch)
        apply_patch(self.settings, sections)

    # --- live updates ---------------------------------------------------------------------

    def on_quote(self, quote: Quote) -> None:
        changed = self.portfolio.apply_tick(quote)
        if self.signal_engine is not None and self.signal_engine.on_tick(quote):
            changed = True
        if changed:
            self.throttle.trigger()

    async def _broadcast_prices(self) -> None:
        await self.publish("portfolio", "goals")

    async def publish(self, *kinds: str) -> None:
        if self.hub.clients:
            for kind in kinds:
                await self.hub.broadcast(self.message(kind))

    def message(self, kind: str) -> dict:
        getters = {
            "portfolio": self.portfolio.view,
            "goals": self.goals_view,
            "regime": lambda: self.regime.last,
            "status": self.status_view,
            "signals": self.signals.today,
            "guard": self.guard_view,
            "in_play": self.in_play_view,
        }
        return {"type": kind, "data": to_json(getters[kind]())}

    def state_messages(self) -> list[dict]:
        return [self.message(kind) for kind in STATE_KINDS]

    # --- views ----------------------------------------------------------------------------

    def guard_view(self) -> Guard:
        alpaca = self.status.snapshot().get("alpaca")
        data_ok = not self.portfolio.view().is_stale and (alpaca is None or alpaca.state == "live")
        return evaluate(self.goals_view(), self.signals, self.clock(), self.settings, data_ok)

    def in_play_view(self) -> list[dict]:
        if self.demo:
            return DEMO_IN_PLAY
        if self.scanner is None or self.signal_engine is None:
            return []
        stats = self.signal_engine.stats
        return [
            {"symbol": s, **stats.get(s, {"change_pct": None, "rvol": None})}
            for s in self.scanner.in_play
        ]

    async def signal_bars(self, signal: Signal) -> list[Bar]:
        if self.demo:
            return demo_bars(signal, self.clock())
        if self.signal_engine is None:
            return []
        return await self.signal_engine.chart_bars(signal, self.clock())

    def record_view(self) -> dict:
        paused = self.signal_engine.paused_setups() if self.signal_engine else []
        setups = {
            name: {
                "live": is_live_allowed(self.engine, name) and name not in paused,
                "practice": (
                    name in PRACTICE_RULES and self.settings.signals.paper_mode and name not in paused
                    and not is_live_allowed(self.engine, name)
                ),
                "backtest": load_stats(self.engine, name),
                "recent": self.signals.record(setup=name),
            }
            for name in SETUPS
        }
        return {
            "engine": self.signals.record(),
            "you": self.signals.record(action="taken"),
            "sonnet_agreed": self.signals.record(verdict="agree"),
            "sonnet_disagreed": self.signals.record(verdict="disagree"),
            "setups": setups,
            "paused": paused,
        }

    def _today(self) -> date:
        return self.clock().astimezone(NY).date()

    def _day_figures(self) -> tuple[Decimal, Decimal] | None:
        """Today's change and the starting value of your Day accounts together, or None when there are none."""
        now = time.monotonic()
        if self._day_cache is not None and now - self._day_cache[0] < 5:
            return self._day_cache[1]
        g = self.accounts.view()["day"]
        figures = None
        if g["count"] and g["day_change"] is not None and g["equity"] is not None and g["equity"] - g["day_change"] > 0:
            figures = (g["day_change"], g["equity"] - g["day_change"])
        self._day_cache = (now, figures)
        return figures

    def practice_limits(self) -> dict:
        """Your real limits as the practice accounts' ceilings: risk per trade and trades a day, and the daily
        loss limit and goal as a percent (a dollar amount is the same share of a Day account's value)."""
        s = self.settings
        day = self._day_figures()
        base = day[1] if day else None
        loss = s.risk.daily_loss_limit_usd / base * 100 if base and s.risk.daily_loss_limit_usd is not None else s.risk.daily_loss_limit_pct
        goal = s.goals.daily_usd / base * 100 if base and s.goals.daily_usd is not None else s.goals.daily_pct
        return {"risk_pct": s.signals.risk_per_trade_pct, "max_new_trades": s.signals.max_trades_per_day, "loss_pct": loss, "goal_pct": goal}

    def goals_view(self) -> GoalsView:
        """A stored daily_pnl row is final. Without one, today comes from a view of today; a
        view still showing an earlier session says nothing about today."""
        view = self.portfolio.view()
        today = self._today()
        since = today - timedelta(days=HISTORY_DAYS)
        with session_scope(self.engine) as session:
            rows = session.scalars(select(DailyPnl).where(DailyPnl.day >= since)).all()
            history = from_rows(rows)
            stored_equity = next((r.equity_start for r in rows if r.day == today), None)
        stored = next((r for r in history if r.day == today), None)
        if stored is not None:
            pnl, equity, complete = stored.pnl, stored_equity, stored.complete
        elif view.trading_day == today:
            pnl, equity = view.day_pnl, view.baseline_equity
            complete = view.day_pnl_complete and not view.baseline_approximate
        else:
            pnl, equity, complete = None, view.baseline_equity, False
        day = self._day_figures()
        if day is not None:  # goals and the loss limit are measured on the accounts you day trade in
            return compute_goals([], day[0], day[1], today, self.settings, True, force_today=True)
        return compute_goals(history, pnl, equity, today, self.settings, complete)

    def status_view(self) -> dict:
        return {
            "sources": self.status.snapshot(),
            "jobs": dict(self.scheduler.status),
            "stream": {"state": self.stream.state, "detail": self.stream.detail},
            "market_open": is_market_open(self.clock()),
            "robinhood_paused": self.auth_paused,
            "reconnect_command": LOGIN_COMMAND,
            "demo": self.demo,
        }
