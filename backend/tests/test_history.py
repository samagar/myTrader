from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.portfolio.equity_log import EquityLog
from mytrader.providers.history import MarketHistory

T0 = datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc)


def test_equity_points_are_throttled_to_one_every_five_minutes(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    now = {"t": T0}
    log = EquityLog(e, lambda: now["t"])
    assert log.record(D("100"))
    now["t"] = T0 + timedelta(minutes=2)
    assert not log.record(D("101"))
    now["t"] = T0 + timedelta(minutes=6)
    assert log.record(D("102"))
    series = log.series(None, D("103"))
    assert [v for _, v in series] == [D("100"), D("102"), D("103")]
    assert log.series(T0 + timedelta(minutes=5))[0][1] == D("102")


@pytest.mark.asyncio
async def test_market_history_caches_rejects_unknown_input_and_survives_a_failure():
    calls = []

    def fetch(sym, period, interval):
        calls.append((sym, period, interval))
        return [(T0, 500.0)]

    h = MarketHistory(fetch)
    assert await h.get("SPY", "1M") == [(T0, 500.0)]
    await h.get("SPY", "1M")
    assert calls == [("SPY", "1mo", "1d")]
    assert await h.get("AAPL", "1M") == [] and await h.get("SPY", "9Y") == []

    def boom(*a):
        raise RuntimeError("down")

    assert await MarketHistory(boom).get("QQQ", "1Y") == []


def test_history_routes_return_points(demo_client, monkeypatch):
    c = demo_client.app.state.container

    async def get(symbol, rng):
        return [(T0, 500.0), (T0 + timedelta(days=1), 505.0)]

    monkeypatch.setattr(c.market_history, "get", get)
    m = demo_client.get("/api/history/market?symbol=SPY&range=1W").json()
    assert m["symbol"] == "SPY" and [p["v"] for p in m["points"]] == [500.0, 505.0]
    p = demo_client.get("/api/history/portfolio?range=1M")
    assert p.status_code == 200 and "points" in p.json()
    assert demo_client.get("/api/history/portfolio?range=2D").status_code == 422
