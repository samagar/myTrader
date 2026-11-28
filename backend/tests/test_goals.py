from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from mytrader.config import Settings
from mytrader.portfolio.goals import DayResult, compute_goals, from_rows

S = Settings()


def day(y, m, d, pct, complete=True):
    return DayResult(date(y, m, d), D(pct) * 500, D(pct), complete)


def test_daily_target_in_dollars():
    g = compute_goals([], D("650"), D("50000"), date(2026, 11, 5), S)
    assert g.today.target_usd == D("1000") and g.today.actual_pct == D("1.3")


def test_goal_hit_at_exactly_two_percent():
    assert compute_goals([], D("1000"), D("50000"), date(2026, 11, 5), S).goal_hit


def test_loss_limit_hit_at_one_percent():
    assert compute_goals([], D("-500"), D("50000"), date(2026, 11, 5), S).loss_limit_hit


def test_red_day_never_raises_next_target():
    g = compute_goals([day(2026, 11, 4, "-3")], D("0"), D("50000"), date(2026, 11, 5), S)
    assert g.today.target_pct == D("2")


def test_november_2026_has_20_trading_days():
    g = compute_goals([], D("0"), D("50000"), date(2026, 11, 5), S)
    assert g.month.trading_days_total == 20 and g.month.trading_day == 4


def test_pace_behind_when_under_expected():
    h = [day(2026, 11, d, "1") for d in (2, 3, 4)]
    assert compute_goals(h, D("500"), D("50000"), date(2026, 11, 5), S).month.pace == "behind"


def test_pdt_warning_under_27500():
    assert compute_goals([], D("0"), D("27000"), date(2026, 11, 5), S).pdt_warning


def test_weekend_reports_last_trading_day():
    h = [day(2026, 11, 6, "1.2")]
    assert compute_goals(h, D("0"), D("50000"), date(2026, 11, 7), S).today.actual_pct == D("1.2")


def test_unknown_today_is_not_zero():
    g = compute_goals([], None, D("50000"), date(2026, 11, 5), S)
    assert g.today.actual_pct is None and g.today.actual_usd is None
    assert not g.today_known and not g.goal_hit and not g.loss_limit_hit
    assert not g.alerts_allowed


def test_unknown_equity_is_not_zero():
    g = compute_goals([], D("-900"), None, date(2026, 11, 5), S)
    assert g.today.actual_pct is None and not g.loss_limit_hit and not g.pdt_warning


def test_incomplete_day_shows_hit_but_blocks_alerts():
    g = compute_goals([], D("-1000"), D("50000"), date(2026, 11, 5), S, today_complete=False)
    assert g.loss_limit_hit and not g.alerts_allowed and g.today.has_estimates


def test_complete_known_day_allows_alerts():
    assert compute_goals([], D("10"), D("50000"), date(2026, 11, 5), S).alerts_allowed


def test_missing_session_is_unknown_not_zero():
    h = [day(2026, 11, 2, "1"), day(2026, 11, 4, "1")]  # 11-03 has no row
    g = compute_goals(h, D("500"), D("50000"), date(2026, 11, 5), S)
    assert g.month.missing_days == 1 and g.month.actual_pct == D("3")
    entry = next(c for c in g.calendar if c.day == date(2026, 11, 3))
    assert entry.pct is None


def test_incomplete_history_flags_estimates():
    h = [day(2026, 11, 4, "1", complete=False)]
    g = compute_goals(h, D("500"), D("50000"), date(2026, 11, 5), S)
    assert g.week.has_estimates and g.month.has_estimates


def test_null_pct_row_counts_as_missing():
    h = [DayResult(date(2026, 11, 4), D("5"), None, True)]
    g = compute_goals(h, D("500"), D("50000"), date(2026, 11, 5), S)
    assert g.week.missing_days >= 1


def test_week_sums_only_current_week():
    h = [day(2026, 11, 2, "1"), day(2026, 10, 30, "5")]
    g = compute_goals(h, D("500"), D("50000"), date(2026, 11, 5), S)
    assert g.week.actual_pct == D("2") and g.week.trading_day == 4 and g.week.trading_days_total == 5


def test_pace_ahead_and_on_track():
    ahead = [day(2026, 11, d, "3") for d in (2, 3, 4)]
    assert compute_goals(ahead, D("1500"), D("50000"), date(2026, 11, 5), S).week.pace == "ahead"
    ok = [day(2026, 11, d, "2") for d in (2, 3, 4)]
    assert compute_goals(ok, D("1000"), D("50000"), date(2026, 11, 5), S).week.pace == "on_track"


def test_from_rows():
    r = SimpleNamespace(day=date(2026, 11, 4), pnl=D("5"), pct=None, equity_start=D("0"), complete=False)
    assert from_rows([r]) == [DayResult(date(2026, 11, 4), D("5"), None, False)]


def test_missing_sessions_do_not_shrink_expected_pace():
    # only today is known (2%); 3 earlier sessions are missing, so the week is behind
    g = compute_goals([], D("1000"), D("50000"), date(2026, 11, 5), S)
    assert g.week.missing_days == 3 and g.week.pace == "behind"
    assert g.month.pace == "behind"


def test_goal_and_loss_limit_in_dollars_are_measured_on_the_day_accounts():
    s = Settings()
    s.goals.daily_usd, s.risk.daily_loss_limit_usd = D("60"), D("30")
    quiet = compute_goals([], D("20"), D("2900"), date(2026, 11, 17), s)
    assert quiet.today.target_usd == D("60") and quiet.loss_limit_usd == D("30") and not quiet.goal_hit and not quiet.loss_limit_hit
    hit = compute_goals([], D("61"), D("2900"), date(2026, 11, 17), s)
    assert hit.goal_hit and not hit.loss_limit_hit
    lost = compute_goals([], D("-31"), D("2900"), date(2026, 11, 17), s)
    assert lost.loss_limit_hit and lost.loss_limit_used_usd == D("31")


def test_a_weekend_shows_the_day_accounts_last_change_but_sends_no_alerts():
    s = Settings()
    s.risk.daily_loss_limit_usd = D("30")
    sat = compute_goals([], D("-35"), D("2900"), date(2026, 11, 21), s, force_today=True)  # a Saturday
    assert sat.today_known and sat.loss_limit_hit and not sat.alerts_allowed
