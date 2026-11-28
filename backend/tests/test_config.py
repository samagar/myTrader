import pytest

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
    assert s.market.history_feed == "sip"
    assert s.server.host == "127.0.0.1"
    assert s.server.port == 8000


def test_yaml_overrides_default(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("goals:\n  daily_pct: 1.5\n")
    assert load_settings(p).goals.daily_pct == Decimal("1.5")


def test_env_overrides_yaml(tmp_path, monkeypatch):
    p = tmp_path / "config.yaml"
    p.write_text("database_url: sqlite:///from_yaml.db\n")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///from_env.db")
    assert load_settings(p).database_url == "sqlite:///from_env.db"


def test_secrets_from_env_and_dotenv(tmp_path, monkeypatch):
    from mytrader import config

    monkeypatch.setenv("ALPACA_API_KEY", "k-env")
    env = tmp_path / "x.env"
    env.write_text("NTFY_TOPIC=topic-file\n")
    monkeypatch.setattr(config, "ENV_FILE", env)
    s = load_settings(None)
    assert s.alpaca_api_key == "k-env"
    assert s.ntfy_topic == "topic-file"


@pytest.mark.parametrize("key", ["alpaca_api_key", "alpaca_api_secret", "ntfy_topic"])
def test_yaml_rejects_secrets(tmp_path, key):
    p = tmp_path / "config.yaml"
    p.write_text(f"{key}: nope\n")
    with pytest.raises(ValueError, match="secrets must live in .env"):
        load_settings(p)


@pytest.mark.parametrize("value", ["0", "-1", "NaN", "Infinity"])
def test_goal_must_be_positive_and_finite(tmp_path, value):
    p = tmp_path / "c.yaml"
    p.write_text(f"goals:\n  weekly_pct: {value}\n")
    with pytest.raises(ValueError):
        load_settings(p)


def test_loss_limit_must_be_positive(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("risk:\n  daily_loss_limit_pct: 0\n")
    with pytest.raises(ValueError):
        load_settings(p)


def test_env_file_can_be_skipped(tmp_path, monkeypatch):
    from mytrader import config

    env = tmp_path / "x.env"
    env.write_text("NTFY_TOPIC=from-env-file\n")
    monkeypatch.setattr(config, "ENV_FILE", env)
    assert load_settings(None).ntfy_topic == "from-env-file"
    assert load_settings(None, use_env_file=False).ntfy_topic == ""


@pytest.mark.parametrize("ai", [
    "monthly_budget_usd: -1", "warn_pct: 0", "pause_pct: 101", "pause_pct: 80",
])
def test_ai_bounds_apply_to_the_config_file(tmp_path, ai):
    p = tmp_path / "c.yaml"
    p.write_text(f"ai:\n  {ai}\n")
    with pytest.raises(ValueError):
        load_settings(p)
