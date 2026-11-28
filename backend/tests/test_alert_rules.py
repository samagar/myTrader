import getpass
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.alerts.dispatcher import Alert, AlertDispatcher
from mytrader.alerts.rules import AlertMonitor
from mytrader.config import REPO_ROOT, Settings
from mytrader.portfolio.goals import compute_goals
from mytrader.providers.robinhood_auth import LOGIN_COMMAND

THU = date(2026, 11, 5)
FRI = date(2026, 11, 6)
NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


class Recorder:
    def __init__(self):
        self.sent = []
        self.error = None

    async def deliver(self, alert):
        if self.error:
            raise self.error
        self.sent.append(alert)


class Clock:
    now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def channel():
    return Recorder()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def monitor(channel, settings, clock):
    return AlertMonitor(AlertDispatcher([channel], settings, clock))


def goals(settings, pnl="2500", equity="100000", complete=True, day=THU):
    return compute_goals([], D(pnl), D(equity), day, settings, today_complete=complete)


def keys(channel):
    return [a.key for a in channel.sent]


async def test_goal_needs_two_syncs_in_a_row(monitor, channel, settings):
    await monitor.evaluate(goals(settings), THU)
    assert channel.sent == []
    await monitor.evaluate(goals(settings), THU)
    assert keys(channel) == ["goal-hit"]
    assert channel.sent[0].title == "Goal hit, lock it in"


async def test_a_dip_between_syncs_restarts_the_count(monitor, channel, settings):
    await monitor.evaluate(goals(settings), THU)
    await monitor.evaluate(goals(settings, pnl="100"), THU)
    await monitor.evaluate(goals(settings), THU)
    assert channel.sent == []


async def test_a_failed_sync_restarts_the_count(monitor, channel, settings):
    await monitor.evaluate(goals(settings), THU)
    monitor.sync_failed()
    await monitor.evaluate(goals(settings), THU)
    assert channel.sent == []


async def test_goal_fires_once_a_day_even_past_the_cooldown(monitor, channel, settings, clock):
    for _ in range(3):
        await monitor.evaluate(goals(settings), THU)
    clock.now = NOW + timedelta(hours=2)
    await monitor.evaluate(goals(settings), THU)
    assert keys(channel) == ["goal-hit"]


async def test_goal_fires_again_the_next_day(monitor, channel, settings, clock):
    for _ in range(2):
        await monitor.evaluate(goals(settings), THU)
    clock.now = NOW + timedelta(minutes=5)
    for _ in range(2):
        await monitor.evaluate(goals(settings, day=FRI), FRI)
    assert keys(channel) == ["goal-hit", "goal-hit"]
    assert [a.dedupe_key for a in channel.sent] == [
        "goal-hit:2026-11-05", "goal-hit:2026-11-06"
    ]


async def test_one_sync_each_side_of_midnight_is_not_two(monitor, channel, settings):
    await monitor.evaluate(goals(settings), THU)
    await monitor.evaluate(goals(settings, day=FRI), FRI)
    assert channel.sent == []


async def test_loss_limit_alert(monitor, channel, settings):
    for _ in range(2):
        await monitor.evaluate(goals(settings, pnl="-1500"), THU)
    assert keys(channel) == ["loss-limit"]


async def test_no_goal_or_loss_alert_when_not_allowed(monitor, channel, settings):
    for _ in range(3):
        await monitor.evaluate(goals(settings, complete=False), THU)
        await monitor.evaluate(goals(settings, pnl="-1500", complete=False), THU)
    assert channel.sent == []


async def test_unknown_day_fires_nothing(monitor, channel, settings):
    unknown = compute_goals([], None, D("100000"), THU, settings)
    for _ in range(3):
        await monitor.evaluate(unknown, THU)
    assert channel.sent == []


async def test_pdt_needs_two_syncs_and_ignores_alerts_allowed(monitor, channel, settings):
    low = goals(settings, pnl="0", equity="26000", complete=False)
    await monitor.evaluate(low, THU)
    assert channel.sent == []
    await monitor.evaluate(low, THU)
    assert keys(channel) == ["pdt-warning"]


async def test_quiet_hours_hold_the_alert_for_a_later_sync(monitor, channel, settings, clock):
    settings.alerts.quiet_start, settings.alerts.quiet_end = "09:00", "11:00"
    for _ in range(2):
        await monitor.evaluate(goals(settings), THU)
    assert channel.sent == []
    settings.alerts.quiet_start = settings.alerts.quiet_end = None
    await monitor.evaluate(goals(settings), THU)
    assert keys(channel) == ["goal-hit"]


async def test_failed_delivery_is_retried(monitor, channel, settings):
    channel.error = RuntimeError("down")
    for _ in range(2):
        await monitor.evaluate(goals(settings), THU)
    channel.error = None
    await monitor.evaluate(goals(settings), THU)
    assert keys(channel) == ["goal-hit"]


async def test_auth_expiry_fires_critical_once(monitor, channel):
    await monitor.auth_expired()
    await monitor.auth_expired()
    assert keys(channel) == ["robinhood-auth"]
    assert channel.sent[0].priority == "critical"


async def test_auth_alert_leaves_out_the_path_username_and_command(monitor, channel):
    """Alerts go to ntfy, a public service. The command stays in the local status and UI."""
    await monitor.auth_expired()
    alert = channel.sent[0]
    assert alert.body == "Robinhood sign-in expired. Open the dashboard to reconnect."
    text = f"{alert.title} {alert.body}"
    for private in (LOGIN_COMMAND, str(REPO_ROOT), REPO_ROOT.parts[2], getpass.getuser(), sys.executable):
        assert private not in text
    for sign in ("/", "\\", "mytrader", "python", " -m "):
        assert sign not in text


async def test_new_expiry_after_recovery_beats_the_cooldown(monitor, channel):
    await monitor.auth_expired()
    monitor.auth_ok()
    await monitor.auth_expired()
    assert keys(channel) == ["robinhood-auth", "robinhood-auth"]


async def test_auth_delivery_failure_is_retried(monitor, channel):
    channel.error = RuntimeError("down")
    await monitor.auth_expired()
    channel.error = None
    await monitor.auth_expired()
    assert keys(channel) == ["robinhood-auth"]


def test_plain_alert_dedupes_on_its_key():
    assert Alert("k", "t", "b").dedupe_key == "k"
    assert replace(Alert("k", "t", "b"), scope="2026-11-05").dedupe_key == "k:2026-11-05"
