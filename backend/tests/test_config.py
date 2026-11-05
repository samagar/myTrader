from decimal import Decimal

from mytrader.config import load_settings


def test_defaults_match_spec():
    s = load_settings(None)
    assert s.goals.daily_pct == Decimal("2")
    assert s.goals.weekly_pct == Decimal("10")
    assert s.goals.monthly_pct == Decimal("40")
    assert s.risk.daily_loss_limit_pct == Decimal("1")
    assert s.risk.pdt_warn_equity == Decimal("27500")
    assert s.alerts.max_per_hour == 6
    assert s.alerts.cooldown_minutes == 30
    assert s.ai.monthly_budget_usd == Decimal("20")
    assert s.ai.warn_pct == 80
    assert s.ai.pause_pct == 100
    assert s.market.stale_after_seconds == 60
    assert s.server.host == "127.0.0.1"
    assert s.server.port == 8000


def test_yaml_overrides_default(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("goals:\n  daily_pct: 1.5\n")
    assert load_settings(p).goals.daily_pct == Decimal("1.5")
