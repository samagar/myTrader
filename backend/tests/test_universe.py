"""Universe and Alpaca assets tests. No network."""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine

from mytrader.config import load_settings
from mytrader.engine.universe import Universe, UniverseMember, build_universe
from mytrader.models import Bar
from mytrader.providers.alpaca_assets import Asset, AlpacaAssets
from mytrader.providers.base import ProviderError
from mytrader.providers.alpaca import FatalProviderError

S = load_settings(None)
D0 = datetime(2026, 10, 1, tzinfo=timezone.utc)


def bars(sym, price, volume, days=25):
    return [
        Bar(sym, D0 + timedelta(days=i), D(price), D(price), D(price), D(price), volume)
        for i in range(days)
    ]


def asset(sym, shortable=True, etb=True):
    return Asset(sym, shortable, etb)


def test_universe_filters_price_and_dollar_volume():
    assets = [asset("AAPL"), asset("CHEAP"), asset("THIN")]
    data = {
        "AAPL": bars("AAPL", "150", 1_000_000),  # $150M
        "CHEAP": bars("CHEAP", "4", 100_000_000),  # $4 stock, big volume
        "THIN": bars("THIN", "50", 100_000),  # $5M a day
    }
    assert [m.symbol for m in build_universe(assets, data, S)] == ["AAPL"]


def test_universe_needs_20_days_of_history():
    assets = [asset("NEW"), asset("OLD")]
    data = {"NEW": bars("NEW", "100", 1_000_000, days=19), "OLD": bars("OLD", "100", 1_000_000, days=20)}
    assert [m.symbol for m in build_universe(assets, data, S)] == ["OLD"]


def test_dollar_volume_is_mean_of_close_times_volume_over_last_20():
    old = bars("X", "1", 1, days=5)  # older sessions must not count
    recent = [
        Bar("X", D0 + timedelta(days=10 + i), D("10"), D("10"), D("10"), D("10") + D(i % 2), 3_000_000)
        for i in range(20)
    ]
    m = build_universe([asset("X")], {"X": old + recent}, S)[0]
    # closes alternate 10, 11: mean close*vol = 3M * 10.5
    assert m.avg_dollar_volume == D("31500000")


def test_price_uses_latest_close_boundary():
    data = {"A": bars("A", "6", 10_000_000)[:-1] + [
        Bar("A", D0 + timedelta(days=30), D("5"), D("5"), D("5"), D("5"), 10_000_000)]}
    assert build_universe([asset("A")], data, S) == []  # price must be > $5, not >= $5


def test_assets_without_bars_and_flags_carry_through():
    data = {"B": bars("B", "100", 1_000_000)}
    out = build_universe([asset("B", shortable=False, etb=False), asset("NOBARS")], data, S)
    assert out == [UniverseMember("B", D("100000000"), False, False)]


def test_unsorted_bars_use_the_latest_by_time():
    b = bars("U", "100", 1_000_000)
    assert build_universe([asset("U")], {"U": list(reversed(b))}, S)


def test_universe_save_and_load_round_trip():
    engine = create_engine("sqlite://")
    u = Universe(engine)
    assert u.load() == []
    members = [UniverseMember("AAPL", D("1234567.891"), True, False)]
    u.save(members)
    assert u.load() == members
    u.save([UniverseMember("MSFT", D("5"), False, False)])  # save replaces
    assert [m.symbol for m in u.load()] == ["MSFT"]


def test_alpaca_assets_never_imports_trading_client():
    text = Path("mytrader/providers/alpaca_assets.py").read_text()
    assert "TradingClient" not in text
    import re

    assert not re.search(r"\.(post|put|delete|patch)\(", text, re.IGNORECASE)
    assert "alpaca.trading" not in text


def _assets_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_list_tradable_is_one_get_with_filters_and_key_headers():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=[
            {"symbol": "AAPL", "tradable": True, "shortable": True, "easy_to_borrow": True},
            {"symbol": "NOPE", "tradable": False, "shortable": True, "easy_to_borrow": True},
            {"symbol": "ZYNE^", "tradable": True, "shortable": False, "easy_to_borrow": False},
            {"symbol": "BRK.B", "tradable": True, "shortable": True, "easy_to_borrow": False},
            {"symbol": "A B", "tradable": True, "shortable": True, "easy_to_borrow": True},
            {"symbol": "abc", "tradable": True, "shortable": True, "easy_to_borrow": True},
        ])

    api = AlpacaAssets("KEYID", "SECRETVAL", client=_assets_client(handler))
    assets = await api.list_tradable()
    assert len(seen) == 1 and seen[0].method == "GET"
    assert seen[0].url.path == "/v2/assets"
    assert dict(seen[0].url.params) == {"status": "active", "asset_class": "us_equity"}
    assert seen[0].headers["APCA-API-KEY-ID"] == "KEYID"
    assert seen[0].headers["APCA-API-SECRET-KEY"] == "SECRETVAL"
    assert seen[0].url.host == "api.alpaca.markets"
    assert assets == [Asset("AAPL", True, True), Asset("BRK.B", True, False)]


async def test_base_url_is_configurable():
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, json=[])

    api = AlpacaAssets("k", "s", base_url="https://paper-api.alpaca.markets",
                       client=_assets_client(handler))
    assert await api.list_tradable() == []
    assert seen == ["paper-api.alpaca.markets"]


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_failures_are_fatal_and_leak_no_keys(status):
    api = AlpacaAssets("KEYID", "SECRETVAL",
                       client=_assets_client(lambda r: httpx.Response(status, text="KEYID SECRETVAL")))
    with pytest.raises(FatalProviderError) as e:
        await api.list_tradable()
    assert "KEYID" not in str(e.value) and "SECRETVAL" not in str(e.value)


async def test_other_failures_are_provider_errors_and_leak_no_keys():
    api = AlpacaAssets("KEYID", "SECRETVAL",
                       client=_assets_client(lambda r: httpx.Response(500, text="SECRETVAL")))
    with pytest.raises(ProviderError) as e:
        await api.list_tradable()
    assert not isinstance(e.value, FatalProviderError)
    assert "SECRETVAL" not in str(e.value)


async def test_network_error_is_provider_error_without_keys():
    def handler(request):
        raise httpx.ConnectError("boom KEYID", request=request)

    api = AlpacaAssets("KEYID", "SECRETVAL", client=_assets_client(handler))
    with pytest.raises(ProviderError) as e:
        await api.list_tradable()
    assert "KEYID" not in str(e.value) and e.value.__cause__ is None


def test_repr_hides_keys():
    assert "SECRETVAL" not in repr(AlpacaAssets("KEYID", "SECRETVAL"))
    assert "KEYID" not in repr(AlpacaAssets("KEYID", "SECRETVAL"))


async def test_paper_keys_fall_back_to_the_paper_host():
    seen = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "api.alpaca.markets":
            return httpx.Response(401, json={"message": "forbidden"})
        return httpx.Response(200, json=[{"symbol": "AAPL", "tradable": True}])

    api = AlpacaAssets("k", "s", client=_assets_client(handler))
    assert [a.symbol for a in await api.list_tradable()] == ["AAPL"]
    assert seen == ["api.alpaca.markets", "paper-api.alpaca.markets"]


async def test_keys_refused_on_both_hosts_is_fatal():
    api = AlpacaAssets("KEYID", "SECRETVAL", client=_assets_client(lambda r: httpx.Response(401, json={})))
    with pytest.raises(FatalProviderError):
        await api.list_tradable()
