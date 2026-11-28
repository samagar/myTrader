"""The demo app end to end: every endpoint tells the same story."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from mytrader.api.app import create_app
from mytrader.config import load_settings
from mytrader.container import Container
from tests.conftest import LocalClient

THU_10AM_ET = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def demo(tmp_path):
    container = Container.demo(
        load_settings(None), clock=lambda: THU_10AM_ET, channels=[], config_path=tmp_path / "config.yaml"
    )
    with LocalClient(create_app(container.settings, container)) as client:
        for _ in range(3):
            client.portal.call(container.tick)
        yield client


def test_endpoints_agree_after_three_ticks(demo):
    portfolio = demo.get("/api/portfolio").json()
    goals = demo.get("/api/goals").json()
    regime = demo.get("/api/regime").json()
    status = demo.get("/api/status").json()

    assert Decimal(portfolio["equity"]) > 0
    assert portfolio["day_pnl"] is not None
    assert goals["today"]["actual_usd"] is not None
    assert portfolio["day_pnl_complete"] is True
    assert portfolio["day_pnl"] == goals["today"]["actual_usd"]
    assert regime["vix"] is not None
    assert status["sources"]["robinhood"]["state"] == "live"
    assert status["robinhood_paused"] is False
