"""A ticker the bars or news source rejects (class shares like BRK-B) must still open with its basic facts."""
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from mytrader.api import routes
from mytrader.providers.base import ProviderError


class _Broken:
    async def technicals(self, symbol):
        raise ProviderError("bars rejected the symbol")

    async def symbol_headlines(self, symbol):
        raise ProviderError("news rejected the symbol")

    def analysed(self, symbol):
        return None


def test_symbol_panel_survives_a_source_that_rejects_the_ticker(demo_client, monkeypatch):
    async def info(symbol):
        return {"symbol": symbol, "name": "Berkshire Hathaway Inc. New", "price": "480.00"}

    monkeypatch.setattr(routes.yahoo_search, "info", info)
    demo_client.app.state.container.morning = _Broken()
    r = demo_client.get("/api/symbol/BRK-B")
    assert r.status_code == 200
    body = r.json()
    assert body["info"]["name"].startswith("Berkshire")
    assert body["technicals"] is None and body["news"] == []
