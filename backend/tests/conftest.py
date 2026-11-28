from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient

from mytrader.api.app import create_app
from mytrader.config import load_settings

LOCAL_URL = "http://127.0.0.1:8000"  # the app refuses any other Host


class LocalClient(TestClient):
    """TestClient at a Host the app accepts. Its websocket_connect ignores base_url and sends
    Host: testserver, so that is pointed here too."""

    def __init__(self, app, **kwargs):
        super().__init__(app, base_url=LOCAL_URL, **kwargs)

    def websocket_connect(self, url, *args, **kwargs):
        return super().websocket_connect(urljoin("ws://127.0.0.1:8000", url), *args, **kwargs)


@pytest.fixture
def client():
    return LocalClient(create_app(load_settings(None)))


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
