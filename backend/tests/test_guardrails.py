from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.alerts.dispatcher import AlertDispatcher
from mytrader.alerts.rules import AlertMonitor
from mytrader.config import Settings
from mytrader.engine.guardrails import evaluate

S = Settings()
NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)  # 10:00 ET


def goals(known=True, goal=False, loss=False, used="0", limit="500", estimate=False):
    return SimpleNamespace(today_known=known, goal_hit=goal, loss_limit_hit=loss, alerts_allowed=known and not estimate,
                           loss_limit_used_usd=None if used is None else D(used),
                           loss_limit_usd=None if limit is None else D(limit))


class Store:
    def __init__(self, taken=()):
        self.taken = list(taken)

    def taken_today(self):
        return self.taken


def sig(r=None):
    return SimpleNamespace(r_multiple=None if r is None else D(r), resolved_at=NOW)


def test_open_by_default():
    g = evaluate(goals(), Store(), NOW, S)
    assert g.state == "open" and g.reasons == [] and g.max_trades == 5


def test_loss_limit_pauses():
    g = evaluate(goals(loss=True), Store(), NOW, S)
    assert g.state == "paused" and "Daily loss limit reached" in g.reasons


def test_max_trades_pauses_only_taken_signals_count():
    assert evaluate(goals(), Store([sig()] * 4), NOW, S).state == "open"
    g = evaluate(goals(), Store([sig()] * 5), NOW, S)
    assert g.state == "paused" and g.trades_today == 5


def test_goal_hit_allows_only_a_plus():
    assert evaluate(goals(goal=True), Store(), NOW, S).state == "a_plus_only"


def test_loss_limit_beats_goal():
    assert evaluate(goals(goal=True, loss=True), Store(), NOW, S).state == "paused"


def test_two_losses_in_a_row_suggests_a_break():
    g = evaluate(goals(), Store([sig("1"), sig("-1"), sig("-0.5")]), NOW, S)
    assert g.streak_losses == 2 and "Take a break" in g.reasons and g.state == "open"


def test_a_win_resets_the_streak():
    assert evaluate(goals(), Store([sig("-1"), sig("-1"), sig("1")]), NOW, S).streak_losses == 0


def test_an_unresolved_trade_doesnt_break_the_streak():
    assert evaluate(goals(), Store([sig("-1"), sig("-1"), sig()]), NOW, S).streak_losses == 2


def test_unknown_day_pnl_is_unknown_not_open():
    g = evaluate(goals(known=False, used=None), Store(), NOW, S)
    assert g.state == "unknown" and g.reasons


def test_max_trades_still_pauses_when_pnl_is_unknown():
    assert evaluate(goals(known=False), Store([sig()] * 5), NOW, S).state == "paused"


def test_estimate_still_applies_the_loss_limit():
    assert evaluate(goals(known=True, loss=True), Store(), NOW, S).state == "paused"


@pytest.mark.parametrize("minutes,warn", [(4, True), (5, False)])
def test_first_five_minutes_warning(minutes, warn):
    t = datetime(2026, 11, 5, 14, 30, tzinfo=timezone.utc) + timedelta(minutes=minutes)
    assert (evaluate(goals(), Store(), t, S).time_warning is not None) is warn


@pytest.mark.parametrize("h,m,warn", [(16, 29, False), (16, 30, True), (18, 29, True), (18, 30, False)])
def test_midday_warning(h, m, warn):
    t = datetime(2026, 11, 5, h, m, tzinfo=timezone.utc)
    assert (evaluate(goals(), Store(), t, S).time_warning is not None) is warn


class Channel:
    def __init__(self):
        self.sent = []

    async def deliver(self, alert):
        self.sent.append(alert)


def monitor():
    channel = Channel()
    return AlertMonitor(AlertDispatcher([channel], S, lambda: NOW)), channel


async def test_signal_alert_text_has_no_symbol_or_dollars():
    m, channel = monitor()
    await m.signal(SimpleNamespace(id=7, score=86, symbol="NVDA"))
    alert = channel.sent[0]
    assert alert.body == "New signal, score 86. Open the dashboard."
    assert "NVDA" not in alert.title + alert.body and "$" not in alert.body


async def test_each_signal_has_its_own_alert_key():
    m, channel = monitor()
    await m.signal(SimpleNamespace(id=7, score=86, symbol="A"))
    await m.signal(SimpleNamespace(id=8, score=86, symbol="B"))
    assert len(channel.sent) == 2


def test_an_estimate_says_so():
    g = evaluate(goals(estimate=True), Store(), NOW, S)
    assert g.state == "open" and any("estimate" in r for r in g.reasons)


def test_stale_data_stops_signals_and_says_why():
    g = evaluate(goals(), Store(), NOW, S, data_ok=False)
    assert g.state == "stale" and any("out of date" in r for r in g.reasons)


def test_no_time_warning_when_the_market_is_shut():
    assert evaluate(goals(), Store(), datetime(2026, 11, 7, 13, 0, tzinfo=timezone.utc), S).time_warning is None
