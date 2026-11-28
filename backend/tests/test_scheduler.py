import asyncio
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest
from sqlalchemy.exc import OperationalError

from mytrader import scheduler as scheduler_module
from mytrader.alerts.channels import DesktopChannel, NtfyChannel
from mytrader.config import load_settings
from mytrader.container import Container
from mytrader.models import Quote
from mytrader.portfolio.stream import QuoteStream, Throttle
from mytrader.portfolio.tables import DailyPnl
from mytrader.db import session_scope
from mytrader.providers.alpaca import AlpacaProvider, FatalProviderError
from mytrader.providers.base import AuthExpired, ProviderError
from mytrader.providers.robinhood_auth import LOGIN_COMMAND, SIGN_IN_NEEDED
from mytrader.providers.fake import FakeQuoteProvider
from mytrader.providers.robinhood_mcp import RobinhoodMcpProvider, ToolNotAllowed
from mytrader.providers.status import StatusRegistry
from mytrader.providers.yahoo import YahooProvider

UTC = timezone.utc
THU = date(2026, 11, 5)
THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)
THU_CLOSE = datetime(2026, 11, 5, 21, 0, tzinfo=UTC)
THU_1605_ET = THU_CLOSE + timedelta(minutes=5)
THANKSGIVING_NOON_ET = datetime(2026, 11, 26, 17, 0, tzinfo=UTC)
HALF_DAY = date(2026, 11, 27)
HALF_DAY_CLOSE = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)  # 1pm ET
SATURDAY_NOON_ET = datetime(2026, 11, 7, 17, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


class Recorder:
    def __init__(self, sent):
        self.sent = sent

    async def deliver(self, alert):
        self.sent.append(alert)


@pytest.fixture
def clock():
    return Clock(THU_10AM_ET)


@pytest.fixture
def thanksgiving_clock(clock):
    clock.now = THANKSGIVING_NOON_ET
    return clock


@pytest.fixture
def sent_alerts():
    return []


@pytest.fixture
def settings():
    return load_settings(None)


@pytest.fixture
def container(settings, clock, sent_alerts, tmp_path):
    return Container.demo(
        settings, clock=clock, channels=[Recorder(sent_alerts)],
        config_path=tmp_path / "config.yaml",
    )


@pytest.fixture
def scheduler(container):
    return container.scheduler


@pytest.fixture
def fake_portfolio(container):
    return container.portfolio_provider


@pytest.fixture
def demo_container_at_goal(container, settings):
    settings.goals.daily_pct = D("0.01")
    return container


@pytest.fixture
def calls(container, monkeypatch):
    """Records sync and close_day in order."""
    order = []
    sync, close_day = container.portfolio.sync, container.portfolio.close_day

    async def spy_sync():
        order.append("sync")
        return await sync()

    def spy_close(day):
        order.append(("close", day))
        close_day(day)

    monkeypatch.setattr(container.portfolio, "sync", spy_sync)
    monkeypatch.setattr(container.portfolio, "close_day", spy_close)
    return order


def pnl_row(container, day):
    with session_scope(container.engine) as s:
        row = s.get(DailyPnl, day)
        return None if row is None else (row.pnl, row.complete)


# --- from the brief ----------------------------------------------------------------------


async def test_goal_hit_alerts_once(demo_container_at_goal, sent_alerts):
    await demo_container_at_goal.tick(); await demo_container_at_goal.tick()
    assert len([a for a in sent_alerts if a.key == "goal-hit"]) == 1


async def test_jobs_skip_market_holiday(scheduler, thanksgiving_clock, fake_portfolio):
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 0


# --- timing ------------------------------------------------------------------------------


async def test_sync_runs_every_45_seconds(container, scheduler, clock, fake_portfolio):
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 1
    clock.advance(seconds=44)
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 1
    clock.advance(seconds=1)
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 2
    await container.stop()


async def test_sync_is_inside_the_staleness_window():
    assert scheduler_module.SYNC_EVERY < timedelta(seconds=load_settings(None).market.stale_after_seconds)


async def test_regime_runs_every_five_minutes(container, scheduler, clock, monkeypatch):
    runs = []
    refresh = container.regime.refresh

    async def spy():
        runs.append(clock.now)
        return await refresh()

    monkeypatch.setattr(container.regime, "refresh", spy)
    await scheduler.run_due()
    clock.advance(seconds=299)
    await scheduler.run_due()
    assert len(runs) == 1
    clock.advance(seconds=1)
    await scheduler.run_due()
    assert len(runs) == 2
    await container.stop()


@pytest.mark.parametrize("moment", [
    datetime(2026, 11, 5, 14, 29, tzinfo=UTC),  # 9:29 ET
    THU_CLOSE,
    SATURDAY_NOON_ET,
])
async def test_no_market_jobs_outside_hours(scheduler, clock, fake_portfolio, moment):
    clock.now = moment
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 0


# --- close -------------------------------------------------------------------------------


async def test_close_syncs_then_closes_at_1605(scheduler, clock, calls, container):
    clock.now = THU_1605_ET - timedelta(seconds=1)
    await scheduler.run_due()
    assert calls == []
    clock.now = THU_1605_ET
    await scheduler.run_due()
    assert calls == ["sync", ("close", THU)]
    assert pnl_row(container, THU) is not None


async def test_close_runs_once(scheduler, clock, calls):
    clock.now = THU_1605_ET
    await scheduler.run_due()
    clock.advance(minutes=2)
    await scheduler.run_due()
    assert calls == ["sync", ("close", THU)]


async def test_half_day_closes_five_minutes_after_the_early_close(scheduler, clock, calls):
    clock.now = HALF_DAY_CLOSE + timedelta(minutes=4)
    await scheduler.run_due()
    assert calls == []
    clock.advance(minutes=1)
    await scheduler.run_due()
    assert calls == ["sync", ("close", HALF_DAY)]


async def test_close_waits_for_a_successful_sync(scheduler, clock, calls, fake_portfolio):
    fake_portfolio.fail_with(ProviderError("down"))
    clock.now = THU_1605_ET
    await scheduler.run_due()
    assert calls == ["sync"]
    fake_portfolio.fail_with(None)
    clock.advance(seconds=30)
    await scheduler.run_due()
    assert calls == ["sync"]  # spaced like any other sync
    clock.advance(seconds=15)
    await scheduler.run_due()
    assert calls == ["sync", "sync", ("close", THU)]


async def test_started_long_after_the_close_leaves_it_to_the_catch_up(scheduler, clock, calls):
    clock.now = THU_1605_ET + timedelta(hours=2)
    await scheduler.run_due()
    assert calls == []


async def test_close_day_never_overlaps_a_sync(container, clock, monkeypatch):
    gate, entered = asyncio.Event(), asyncio.Event()
    get_accounts = container.portfolio_provider.get_accounts

    async def blocked():
        entered.set()
        await gate.wait()
        return await get_accounts()

    monkeypatch.setattr(container.portfolio_provider, "get_accounts", blocked)
    closed = []
    monkeypatch.setattr(container.portfolio, "close_day", closed.append)
    running = asyncio.create_task(container.tick())
    await entered.wait()
    closing = asyncio.create_task(container.close_session(THU))
    await asyncio.sleep(0.01)
    assert closed == []
    gate.set()
    await asyncio.gather(running, closing)
    assert closed == [THU]


async def test_sync_and_close_both_hold_the_job_lock(container, monkeypatch):
    held = []
    sync, close_day = container.portfolio.sync, container.portfolio.close_day

    async def spy_sync():
        held.append(container._job_lock.locked())
        return await sync()

    def spy_close(day):
        held.append(container._job_lock.locked())
        close_day(day)

    monkeypatch.setattr(container.portfolio, "sync", spy_sync)
    monkeypatch.setattr(container.portfolio, "close_day", spy_close)
    await container.tick()
    await container.close_session(THU)
    assert held == [True, True, True]


async def test_close_failure_is_retried(scheduler, clock, container, monkeypatch):
    clock.now = THU_1605_ET
    real = container.portfolio.close_day
    monkeypatch.setattr(
        container.portfolio, "close_day",
        lambda day: (_ for _ in ()).throw(OperationalError("x", {}, Exception("locked"))),
    )
    await scheduler.run_due()
    assert container.status_view()["jobs"]["close"].error == "OperationalError"
    monkeypatch.setattr(container.portfolio, "close_day", real)
    clock.advance(seconds=45)
    await scheduler.run_due()
    assert pnl_row(container, THU) is not None
    assert container.status_view()["jobs"]["close"].error is None


# --- auth --------------------------------------------------------------------------------


async def test_auth_expiry_stops_polling_and_alerts_once(container, fake_portfolio, sent_alerts):
    fake_portfolio.fail_with(AuthExpired("sign in"))
    for _ in range(3):
        await container.tick()
    assert fake_portfolio.sync_calls == 1
    assert [a.key for a in sent_alerts] == ["robinhood-auth"]
    assert sent_alerts[0].priority == "critical"
    assert container.status_view()["robinhood_paused"] is True
    assert container.status.snapshot()["robinhood"].state == "reauth"


async def test_auth_expiry_on_realized_alone_also_pauses(container, fake_portfolio):
    fake_portfolio.fail_realized_with(AuthExpired("sign in"))
    await container.tick()
    await container.tick()
    assert fake_portfolio.sync_calls == 1


async def test_reconnect_lets_the_next_sync_retry(container, fake_portfolio):
    fake_portfolio.fail_with(AuthExpired("sign in"))
    await container.tick()
    fake_portfolio.fail_with(None)
    assert container.reconnect() == LOGIN_COMMAND
    assert container.status_view()["robinhood_paused"] is False
    assert await container.tick() is True
    assert fake_portfolio.sync_calls == 2
    assert container.status.snapshot()["robinhood"].state == "live"


def test_login_command_works_when_pasted_anywhere(tmp_path):
    assert sys.executable in LOGIN_COMMAND
    done = subprocess.run(
        f"{LOGIN_COMMAND} --help", shell=True, cwd=tmp_path, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert "--forget" in done.stdout


def test_status_and_sign_in_error_carry_the_same_command(container):
    assert container.status_view()["reconnect_command"] == LOGIN_COMMAND
    assert LOGIN_COMMAND in SIGN_IN_NEEDED


async def test_sync_now_runs_when_the_market_is_closed_and_records_the_job(
    scheduler, clock, fake_portfolio
):
    clock.now = SATURDAY_NOON_ET
    await scheduler.sync_now()
    assert fake_portfolio.sync_calls == 1
    assert scheduler.status["sync"].error is None


async def test_stop_cancels_a_sync_still_running(container, fake_portfolio, monkeypatch):
    stuck = asyncio.Event()

    async def hang():
        stuck.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(fake_portfolio, "get_accounts", hang)
    container.sync_soon()
    await asyncio.wait_for(stuck.wait(), 1)
    await asyncio.wait_for(container.stop(), 1)
    assert not container._background


async def test_same_expiry_alerts_once_across_a_reconnect(container, fake_portfolio, sent_alerts):
    fake_portfolio.fail_with(AuthExpired("sign in"))
    await container.tick()
    container.reconnect()  # pressed before the sign-in command has finished
    await container.tick()
    assert fake_portfolio.sync_calls == 2
    assert len(sent_alerts) == 1


async def test_a_later_expiry_alerts_again(container, fake_portfolio, sent_alerts):
    fake_portfolio.fail_with(AuthExpired("sign in"))
    await container.tick()
    fake_portfolio.fail_with(None)
    container.reconnect()
    await container.tick()
    fake_portfolio.fail_with(AuthExpired("sign in"))
    await container.tick()
    assert [a.key for a in sent_alerts] == ["robinhood-auth", "robinhood-auth"]


async def test_close_is_left_to_the_catch_up_while_paused(scheduler, clock, container, calls,
                                                          fake_portfolio):
    fake_portfolio.fail_with(AuthExpired("sign in"))
    await container.tick()
    calls.clear()
    clock.now = THU_1605_ET
    await scheduler.run_due()
    assert calls == []


# --- failures ----------------------------------------------------------------------------


async def test_tool_not_allowed_keeps_the_scheduler_running(scheduler, clock, fake_portfolio,
                                                            container):
    fake_portfolio.fail_with(ToolNotAllowed("nope"))
    await scheduler.run_due()
    assert container.status.snapshot()["robinhood"].state == "down"
    assert container.status_view()["jobs"]["sync"].error is not None
    fake_portfolio.fail_with(None)
    clock.advance(seconds=45)
    await scheduler.run_due()
    assert container.status_view()["jobs"]["sync"].error is None
    await container.stop()


async def test_database_error_is_caught_and_recorded(scheduler, clock, container, monkeypatch):
    async def broken():
        raise OperationalError("SELECT secret", {}, Exception("locked"))

    monkeypatch.setattr(container.portfolio, "sync", broken)
    await scheduler.run_due()
    job = container.status_view()["jobs"]["sync"]
    assert job.error == "OperationalError"  # the type only: SQL text can carry data
    assert job.last_ok is None
    await container.stop()


async def test_regime_failure_does_not_stop_the_sync(scheduler, container, monkeypatch,
                                                     fake_portfolio):
    async def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(container.regime, "refresh", broken)
    await scheduler.run_due()
    assert container.status_view()["jobs"]["regime"].error == "RuntimeError"
    assert fake_portfolio.sync_calls == 1
    await container.stop()


async def test_a_hung_job_times_out(scheduler, container, monkeypatch):
    async def hung():
        await asyncio.sleep(60)

    monkeypatch.setattr(scheduler_module, "JOB_TIMEOUT", 0.01)
    monkeypatch.setattr(container.portfolio, "sync", hung)
    await scheduler.run_due()
    assert container.status_view()["jobs"]["sync"].error == "TimeoutError"
    await container.stop()


async def test_failed_sync_breaks_the_alert_run(demo_container_at_goal, fake_portfolio, sent_alerts):
    await demo_container_at_goal.tick()
    fake_portfolio.fail_with(ProviderError("down"))
    await demo_container_at_goal.tick()
    fake_portfolio.fail_with(None)
    await demo_container_at_goal.tick()
    assert sent_alerts == []


async def test_sync_exception_also_breaks_the_alert_run(demo_container_at_goal, sent_alerts,
                                                        monkeypatch):
    c = demo_container_at_goal
    await c.tick()
    sync = c.portfolio.sync

    async def broken():
        raise RuntimeError("boom")

    monkeypatch.setattr(c.portfolio, "sync", broken)
    with pytest.raises(RuntimeError):
        await c.tick()
    monkeypatch.setattr(c.portfolio, "sync", sync)
    await c.tick()
    assert sent_alerts == []


async def test_hung_sync_breaks_the_alert_run(demo_container_at_goal, sent_alerts, clock,
                                              monkeypatch):
    c = demo_container_at_goal
    await c.tick()
    sync = c.portfolio.sync

    async def hung():
        await asyncio.sleep(60)

    monkeypatch.setattr(scheduler_module, "JOB_TIMEOUT", 0.01)
    monkeypatch.setattr(c.portfolio, "sync", hung)
    await c.scheduler.run_due()
    assert c.status_view()["jobs"]["sync"].error == "TimeoutError"
    monkeypatch.setattr(c.portfolio, "sync", sync)
    await c.tick()
    assert sent_alerts == []
    await c.stop()


async def test_paused_sync_breaks_the_alert_run(demo_container_at_goal, sent_alerts):
    c = demo_container_at_goal
    await c.tick()
    c.auth_paused = True
    await c.tick()
    c.auth_paused = False
    await c.tick()
    assert [a for a in sent_alerts if a.key == "goal-hit"] == []


async def test_failed_close_step_breaks_the_alert_run(demo_container_at_goal, sent_alerts,
                                                      monkeypatch):
    c = demo_container_at_goal
    await c.tick()

    def broken(day):
        raise RuntimeError("boom")

    real = c.portfolio.close_day
    monkeypatch.setattr(c.portfolio, "close_day", broken)
    with pytest.raises(RuntimeError):
        await c.close_session(THU)
    monkeypatch.setattr(c.portfolio, "close_day", real)
    await c.tick()
    assert sent_alerts == []


async def test_cancelling_a_sync_stays_a_cancellation(demo_container_at_goal, monkeypatch):
    c = demo_container_at_goal
    entered = asyncio.Event()

    async def hung():
        entered.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(c.portfolio, "sync", hung)
    task = asyncio.create_task(c.tick())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled()
    assert not c._job_lock.locked()


# --- goals -------------------------------------------------------------------------------


async def test_approximate_day_fires_no_goal_alert(demo_container_at_goal, sent_alerts, monkeypatch):
    c = demo_container_at_goal
    real = c.portfolio.view

    def approximate():
        from dataclasses import replace

        return replace(real(), baseline_approximate=True)

    monkeypatch.setattr(c.portfolio, "view", approximate)
    await c.tick()
    await c.tick()
    assert [a for a in sent_alerts if a.key == "goal-hit"] == []
    assert c.goals_view().alerts_allowed is False


async def test_goals_agree_with_the_view(container):
    await container.tick()
    assert container.goals_view().today.actual_usd == container.portfolio.view().day_pnl


async def test_stored_row_is_final_over_the_view(container, clock):
    await container.tick()
    with session_scope(container.engine) as s:
        s.add(DailyPnl(day=THU, pnl=D("123"), pct=D("1"), equity_start=D("12300"), complete=False))
    goals = container.goals_view()
    assert goals.today.actual_usd == D("123")
    assert goals.today.has_estimates is True


async def test_yesterdays_view_is_not_todays_number(container, clock):
    await container.tick()
    clock.advance(days=1)
    goals = container.goals_view()
    assert goals.today.actual_usd is None
    assert goals.today_known is False


async def test_unknown_today_stays_unknown(container, clock):
    goals = container.goals_view()
    assert goals.today.actual_pct is None
    assert goals.today.target_usd is None


# --- stream ------------------------------------------------------------------------------


class ScriptedQuotes(FakeQuoteProvider):
    """Streams from a queue, so a test feeds ticks one at a time."""

    def __init__(self):
        super().__init__()
        self.subscriptions = []
        self.queue = asyncio.Queue()

    async def stream_quotes(self, symbols):
        self.subscriptions.append(list(symbols))
        while True:
            item = await self.queue.get()
            if isinstance(item, Exception):
                raise item
            yield item


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def test_stream_subscribes_to_always_symbols_and_holdings():
    quotes, seen = ScriptedQuotes(), []
    stream = QuoteStream(quotes, seen.append, StatusRegistry())
    await stream.ensure(["AAPL"])
    await settle()
    assert quotes.subscriptions == [["SPY", "QQQ", "AAPL"]]
    tick = Quote("AAPL", D("1"), D("1"), THU_10AM_ET)
    quotes.queue.put_nowait(tick)
    await settle()
    assert seen == [tick]
    assert stream.state == "running"
    await stream.stop()
    assert stream.state == "stopped"


async def test_stream_restarts_only_when_held_symbols_change():
    quotes = ScriptedQuotes()
    stream = QuoteStream(quotes, lambda q: None, StatusRegistry())
    await stream.ensure(["AAPL", "MSFT"])
    await settle()
    await stream.ensure(["MSFT", "AAPL"])
    await settle()
    assert len(quotes.subscriptions) == 1
    await stream.ensure(["AAPL"])
    await settle()
    assert quotes.subscriptions[-1] == ["SPY", "QQQ", "AAPL"]
    assert len(quotes.subscriptions) == 2
    await stream.stop()


async def test_stream_failure_with_fresh_syncs_is_not_stale(container, clock, monkeypatch):
    await container.tick()
    monkeypatch.setattr(QuoteStream, "state", "failed")
    clock.advance(seconds=30)
    assert container.status_view()["stream"]["state"] == "failed"
    assert container.portfolio.view().is_stale is False


async def test_fatal_stream_error_records_status_and_stays_down():
    quotes, status = ScriptedQuotes(), StatusRegistry()
    stream = QuoteStream(quotes, lambda q: None, status)
    await stream.ensure(["AAPL"])
    await settle()
    quotes.queue.put_nowait(FatalProviderError("keys rejected"))
    await settle()
    assert status.snapshot()["alpaca"].state == "down"
    assert stream.state == "failed"
    assert stream.detail == "keys rejected"
    await stream.ensure(["MSFT"])
    await settle()
    assert len(quotes.subscriptions) == 1


async def test_other_stream_error_restarts_on_the_next_pass():
    quotes = ScriptedQuotes()
    stream = QuoteStream(quotes, lambda q: None, StatusRegistry())
    await stream.ensure(["AAPL"])
    await settle()
    quotes.queue.put_nowait(ProviderError("dropped"))
    await settle()
    assert stream.state == "stopped"
    await stream.ensure(["AAPL"])
    await settle()
    assert len(quotes.subscriptions) == 2
    await stream.stop()


async def test_bad_tick_handler_does_not_kill_the_stream():
    quotes = ScriptedQuotes()

    def broken(quote):
        raise ValueError("boom")

    stream = QuoteStream(quotes, broken, StatusRegistry())
    await stream.ensure(["AAPL"])
    await settle()
    quotes.queue.put_nowait(Quote("AAPL", D("1"), D("1"), THU_10AM_ET))
    await settle()
    assert stream.state == "running"
    await stream.stop()


async def test_fatal_stream_error_leaves_polling_running(container, scheduler, clock, fake_portfolio,
                                                         monkeypatch):
    async def refused(symbols):
        raise FatalProviderError("keys rejected")
        yield

    monkeypatch.setattr(container.quote_provider, "stream_quotes", refused)
    await scheduler.run_due()
    await settle()
    assert container.status_view()["stream"]["state"] == "failed"
    clock.advance(seconds=45)
    await scheduler.run_due()
    assert fake_portfolio.sync_calls == 2


async def test_scheduler_runs_the_stream_only_in_market_hours(container, scheduler, clock):
    await scheduler.run_due()
    await settle()
    assert container.stream.state == "running"
    clock.now = THU_CLOSE
    await scheduler.run_due()
    assert container.stream.state == "stopped"


async def test_stream_tick_reprices_the_container(container, clock):
    await container.tick()
    before = container.portfolio.view()
    symbol = before.positions[0].symbol
    at = clock.now + timedelta(seconds=1)
    container.on_quote(Quote(symbol, before.positions[0].price + 1, D("1"), at))
    after = container.portfolio.view()
    assert after.day_pnl == before.day_pnl + before.positions[0].qty
    assert after.as_of == at
    assert after.synced_at == before.synced_at
    await container.stop()


async def test_throttle_flushes_at_most_once_per_interval():
    flushed = []

    async def flush():
        flushed.append(asyncio.get_running_loop().time())

    throttle = Throttle(0.05, flush)
    for _ in range(20):
        throttle.trigger()
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.07)
    assert 2 <= len(flushed) <= 6
    assert all(b - a >= 0.045 for a, b in zip(flushed, flushed[1:]))


async def test_throttle_sends_the_last_change_with_no_later_tick():
    flushed = []

    async def flush():
        flushed.append(1)

    throttle = Throttle(0.01, flush)
    throttle.trigger()
    await asyncio.sleep(0.03)
    throttle.trigger()
    throttle.trigger()
    await asyncio.sleep(0.03)
    assert len(flushed) == 2


async def test_throttle_survives_a_failing_flush():
    calls = []

    async def flush():
        calls.append(1)
        raise RuntimeError("boom")

    throttle = Throttle(0.0, flush)
    throttle.trigger()
    await asyncio.sleep(0.01)
    throttle.trigger()
    await asyncio.sleep(0.01)
    assert len(calls) == 2


def test_broadcasts_are_limited_to_one_a_second(container):
    assert container.throttle.interval == 1.0


# --- demo and real wiring ----------------------------------------------------------------


async def test_demo_shows_movement_with_no_network(settings, tmp_path):
    clock = Clock(THU_10AM_ET)
    c = Container.demo(settings, clock=clock, config_path=tmp_path / "c.yaml")
    first = (await c.portfolio.sync()).day_pnl
    clock.advance(minutes=1)
    second = (await c.portfolio.sync()).day_pnl
    assert first is not None and second != first
    regime = await c.regime.refresh()
    assert regime.vix is not None and regime.sectors_up is not None


async def test_demo_stream_yields_ticks(container):
    symbols = ["SPY", "AAPL"]
    stream = container.quote_provider.stream_quotes(symbols)
    seen = [await anext(stream) for _ in range(2)]
    assert sorted(q.symbol for q in seen) == sorted(symbols)
    await stream.aclose()


async def test_demo_has_goal_history(container):
    goals = container.goals_view()
    assert goals.month.actual_pct is not None


def test_demo_clock_runs_in_a_session():
    from mytrader.container import demo_clock
    from mytrader.portfolio.calendar import is_market_open

    assert is_market_open(demo_clock()())


def test_real_wires_real_providers_without_touching_anything(tmp_path, monkeypatch):
    import keyring

    def no_keychain(*args):
        raise AssertionError("the Keychain was touched")

    monkeypatch.setattr(keyring, "get_password", no_keychain)
    settings = load_settings(None)
    settings.database_url = f"sqlite:///{tmp_path}/real.db"
    settings.robinhood.callback_port = 60123
    c = Container.real(settings)
    assert isinstance(c.portfolio_provider, RobinhoodMcpProvider)
    assert isinstance(c.quote_provider, AlpacaProvider)
    assert isinstance(c.yahoo, YahooProvider)
    assert [type(ch) for ch in c.dispatcher.channels] == [DesktopChannel, NtfyChannel]


def test_real_uses_the_configured_callback_port(tmp_path, monkeypatch):
    from mytrader import container as container_module

    ports = []
    monkeypatch.setattr(container_module, "background_session", ports.append)
    settings = load_settings(None)
    settings.database_url = f"sqlite:///{tmp_path}/real.db"
    settings.robinhood.callback_port = 60123
    c = Container.real(settings)
    c.portfolio_provider._session_factory()
    assert ports == [60123]


def test_relative_database_is_anchored_to_the_repo(monkeypatch, tmp_path):
    from mytrader.config import REPO_ROOT
    from mytrader.container import database_url

    assert database_url("sqlite:///data/mytrader.db") == f"sqlite:///{REPO_ROOT}/data/mytrader.db"
    assert database_url(f"sqlite:///{tmp_path}/x.db") == f"sqlite:///{tmp_path}/x.db"


async def test_run_loop_outlives_a_failing_pass(scheduler, monkeypatch):
    passes = []

    async def broken():
        passes.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler, "run_due", broken)
    monkeypatch.setattr(scheduler_module, "POLL_SECONDS", 0)
    task = asyncio.create_task(scheduler.run())
    for _ in range(200):
        await asyncio.sleep(0)
    task.cancel()
    assert len(passes) >= 3


async def test_scan_runs_once_a_minute_after_second_5_and_never_stacks():
    started, gate = [], asyncio.Event()

    class Jobs:
        async def tick(self):
            return True

        async def refresh_regime(self):
            pass

        async def follow_holdings(self):
            pass

        async def movers(self):
            pass

        async def publish(self, *kinds):
            pass

        async def scan(self):
            started.append(1)
            await gate.wait()

    now = datetime(2026, 11, 5, 15, 0, 6, tzinfo=timezone.utc)
    s = scheduler_module.Scheduler(Jobs(), lambda: now)
    await s.run_due()
    await asyncio.sleep(0)
    await s.run_due()
    await asyncio.sleep(0)
    assert len(started) == 1
    gate.set()
    await s.cancel_tasks()


async def test_no_scan_in_the_first_5_seconds_of_a_minute():
    calls = []

    class Jobs:
        async def tick(self):
            return True

        async def refresh_regime(self):
            pass

        async def follow_holdings(self):
            pass

        async def movers(self):
            pass

        async def publish(self, *kinds):
            pass

        async def scan(self):
            calls.append(1)

    now = datetime(2026, 11, 5, 15, 0, 2, tzinfo=timezone.utc)
    s = scheduler_module.Scheduler(Jobs(), lambda: now)
    await s.run_due()
    await asyncio.sleep(0)
    assert calls == []
    await s.cancel_tasks()


def test_premarket_window_and_nightly_times():
    et = lambda h, m: datetime(2026, 11, 5, 5, 0, tzinfo=timezone.utc) + timedelta(hours=h, minutes=m)
    assert scheduler_module.in_premarket(et(7, 0)) and scheduler_module.in_premarket(et(9, 29))
    assert not scheduler_module.in_premarket(et(6, 59)) and not scheduler_module.in_premarket(et(9, 30))
    assert not scheduler_module.in_premarket(datetime(2026, 11, 7, 13, 0, tzinfo=timezone.utc))  # Saturday
    assert scheduler_module.nightly_due(et(20, 0)) == date(2026, 11, 5)
    assert scheduler_module.nightly_due(et(19, 59)) is None
    assert scheduler_module.nightly_due(datetime(2026, 11, 8, 1, 0, tzinfo=timezone.utc)) is None  # Sat night
