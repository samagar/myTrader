import asyncio
import logging
import subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest

from mytrader.alerts import channels
from mytrader.alerts.channels import DesktopChannel, NtfyChannel
from mytrader.alerts.dispatcher import Alert, AlertDispatcher
from mytrader.config import Settings

NY = ZoneInfo("America/New_York")


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 11, 4, 12, 0, tzinfo=NY)

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)

    def set(self, hhmm: str):
        h, m = map(int, hhmm.split(":"))
        self.now = self.now.replace(hour=h, minute=m)


class Recorder:
    def __init__(self):
        self.delivered = []

    async def deliver(self, alert):
        self.delivered.append(alert)


class Broken:
    async def deliver(self, alert):
        raise RuntimeError("secret-topic-123")


def alert(key, priority="normal"):
    return Alert(key, "T", "B", priority)


def make(channels_, clock, **alerts):
    return AlertDispatcher(channels_, Settings(alerts=alerts), clock)


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def rec():
    return Recorder()


@pytest.fixture
def dispatcher(rec, clock):
    return make([rec], clock)


@pytest.fixture
def dispatcher_quiet_22_to_7(rec, clock):
    return make([rec], clock, quiet_start="22:00", quiet_end="07:00")


async def test_seventh_alert_in_an_hour_is_capped(dispatcher):
    results = [await dispatcher.send(alert(f"k{i}")) for i in range(7)]
    assert results[:6] == ["sent"] * 6 and results[6] == "capped"


async def test_cap_is_rolling_60_minutes(dispatcher, clock):
    for i in range(6):
        await dispatcher.send(alert(f"k{i}"))
        clock.advance(minutes=5)  # sends at :00 ... :25, now :30
    assert await dispatcher.send(alert("x")) == "capped"
    clock.advance(minutes=30)  # :60 -> first send has aged out
    assert await dispatcher.send(alert("y")) == "sent"


async def test_critical_skips_cap(dispatcher):
    for i in range(6):
        await dispatcher.send(alert(f"k{i}"))
    assert await dispatcher.send(alert("c", "critical")) == "sent"


async def test_same_key_within_30_minutes_is_cooldown(dispatcher, clock):
    await dispatcher.send(alert("a"))
    clock.advance(minutes=29)
    assert await dispatcher.send(alert("a")) == "cooldown"
    clock.advance(minutes=2)
    assert await dispatcher.send(alert("a")) == "sent"


async def test_critical_keeps_cooldown(dispatcher, clock):
    await dispatcher.send(alert("a", "critical"))
    assert await dispatcher.send(alert("a", "critical")) == "cooldown"


async def test_capped_and_cooldown_results_do_not_count_as_sends(dispatcher, clock):
    for i in range(6):
        await dispatcher.send(alert(f"k{i}"))
    clock.advance(minutes=31)
    # six old sends still inside the hour; capped must not extend the window or set cooldown
    assert await dispatcher.send(alert("z")) == "capped"
    clock.advance(minutes=30)
    assert await dispatcher.send(alert("z")) == "sent"


async def test_quiet_hours_cross_midnight(dispatcher_quiet_22_to_7, clock):
    clock.set("23:30")
    assert await dispatcher_quiet_22_to_7.send(alert("a")) == "quiet"
    clock.set("06:59")
    assert await dispatcher_quiet_22_to_7.send(alert("b")) == "quiet"
    clock.set("07:00")
    assert await dispatcher_quiet_22_to_7.send(alert("c")) == "sent"


async def test_quiet_hours_use_new_york_time_whatever_the_clock_zone(rec):
    utc = datetime(2026, 11, 5, 4, 30, tzinfo=timezone.utc)  # 23:30 the night before in New York
    d = make([rec], lambda: utc, quiet_start="22:00", quiet_end="07:00")
    assert await d.send(alert("a")) == "quiet"


async def test_no_quiet_hours_by_default(dispatcher, clock):
    clock.set("03:00")
    assert await dispatcher.send(alert("a")) == "sent"


async def test_critical_ignores_quiet_hours(dispatcher_quiet_22_to_7, clock):
    clock.set("23:30")
    assert await dispatcher_quiet_22_to_7.send(alert("a", priority="critical")) == "sent"


async def test_failed_channel_does_not_stop_others(rec, clock, caplog):
    d = make([Broken(), rec], clock)
    with caplog.at_level(logging.WARNING):
        assert await d.send(alert("a")) == "sent"
    assert len(rec.delivered) == 1
    assert "secret-topic-123" not in caplog.text


async def test_all_channels_failing_returns_failed_and_records_nothing(clock, caplog):
    d = make([Broken()], clock)
    with caplog.at_level(logging.ERROR):
        assert await d.send(alert("a")) == "failed"
    assert "not delivered" in caplog.text
    # no cooldown, no cap use
    d.channels = [Recorder()]
    assert await d.send(alert("a")) == "sent"


def test_alert_settings_reject_bad_quiet_time():
    with pytest.raises(ValueError):
        Settings(alerts={"quiet_start": "25:00"})
    with pytest.raises(ValueError):
        Settings(alerts={"quiet_start": "7"})


# --- channels ---------------------------------------------------------------

async def test_desktop_passes_text_via_argv_without_shell(monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))

    monkeypatch.setattr(channels.subprocess, "run", fake_run)
    title = 'He said "hi" \\ ; $(rm -rf /) \' end run'
    body = 'back\\slash "quote" \\" tail'
    await DesktopChannel().deliver(Alert("k", title, body))
    cmd, kw = calls[0]
    assert isinstance(cmd, list) and not kw.get("shell")
    assert cmd[0] == "osascript"
    assert cmd[-3:] == ["--", title, body]  # unchanged, last args
    script = " ".join(cmd[1:-3])
    assert title not in script and body not in script and "argv" in script


async def test_desktop_failure_raises(monkeypatch):
    def fake_run(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(channels.subprocess, "run", fake_run)
    with pytest.raises(subprocess.CalledProcessError):
        await DesktopChannel().deliver(alert("a"))


async def test_ntfy_posts_ascii_safe_title_and_utf8_body():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["content"] = request.content
        return httpx.Response(200)

    ch = NtfyChannel("my-topic", transport=httpx.MockTransport(handler))
    await ch.deliver(Alert("k", "Day P&L −$12", "Down −2% $", "critical"))
    assert seen["url"] == "https://ntfy.sh/my-topic"
    seen["headers"]["Title"].encode("ascii")  # must be header-safe
    assert seen["headers"]["Title"].startswith("=?UTF-8?B?")
    assert seen["content"] == "Down −2% $".encode()
    assert seen["headers"]["Priority"] == "urgent"


async def test_ntfy_ascii_title_unchanged():
    seen = {}

    def handler(request):
        seen["title"] = request.headers["Title"]
        return httpx.Response(200)

    await NtfyChannel("t", transport=httpx.MockTransport(handler)).deliver(Alert("k", "Plain $ title", "b"))
    assert seen["title"] == "Plain $ title"


async def test_ntfy_skipped_without_topic():
    def handler(request):
        raise AssertionError("no request expected")

    await NtfyChannel("", transport=httpx.MockTransport(handler)).deliver(alert("a"))


async def test_ntfy_http_error_raises_without_leaking_topic_in_dispatcher_log(clock, caplog):
    ch = NtfyChannel("sekrit-topic", transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    d = make([ch], clock)
    with caplog.at_level(logging.DEBUG):
        assert await d.send(alert("a")) == "failed"
    assert "sekrit-topic" not in caplog.text


class SlowRecorder(Recorder):
    async def deliver(self, alert):
        await asyncio.sleep(0.01)  # yield so unserialized sends would interleave
        await super().deliver(alert)


async def test_concurrent_sends_with_one_key_deliver_once(clock):
    slow = SlowRecorder()
    d = make([slow], clock)
    results = await asyncio.gather(*(d.send(alert("same")) for _ in range(5)))
    assert sorted(results) == ["cooldown"] * 4 + ["sent"]
    assert len(slow.delivered) == 1


async def test_many_concurrent_sends_cannot_exceed_cap(clock):
    slow = SlowRecorder()
    d = make([slow], clock)
    results = await asyncio.gather(*(d.send(alert(f"k{i}")) for i in range(20)))
    assert results.count("sent") == 6 and results.count("capped") == 14
    assert len(slow.delivered) == 6
