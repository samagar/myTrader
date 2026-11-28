from decimal import Decimal as D

from mytrader.providers.yahoo import YahooProvider


async def test_vix_level_and_change():
    p = YahooProvider(fetch=lambda: [15.0, 16.5, 17.25])
    assert await p.get_vix() == (D("17.25"), D("0.75"))


async def test_vix_none_on_nan():
    assert await YahooProvider(fetch=lambda: [15.0, float("nan")]).get_vix() is None


async def test_vix_none_on_empty_or_short():
    assert await YahooProvider(fetch=lambda: []).get_vix() is None
    assert await YahooProvider(fetch=lambda: [15.0]).get_vix() is None


async def test_vix_none_on_exception():
    def boom():
        raise RuntimeError("network")

    assert await YahooProvider(fetch=boom).get_vix() is None
