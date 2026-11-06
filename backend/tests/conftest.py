import pytest
from fastapi.testclient import TestClient

from mytrader.api.app import create_app
from mytrader.config import load_settings


@pytest.fixture
def client():
    return TestClient(create_app(load_settings(None)))


@pytest.fixture(autouse=True)
def hermetic_config(monkeypatch, tmp_path):
    """Ignore any real repo-root config.yaml / .env and config-related env vars."""
    from mytrader import config

    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", tmp_path / "no-config.yaml")
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "no.env")
    for name in (
        "GOALS", "RISK", "ALERTS", "AI", "MARKET", "SERVER", "ROBINHOOD", "DATABASE_URL",
        "ALPACA_API_KEY", "ALPACA_API_SECRET", "NTFY_TOPIC",
    ):
        monkeypatch.delenv(name, raising=False)
