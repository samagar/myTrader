from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.postmortem import PostMortem
from mytrader.portfolio.paper import PaperBook
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures
from tests.test_postmortem import DAILY, SPY, SPY_DAILY, bars, flat, trade

NOW = datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc)


@pytest.fixture
def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/p.db")
    Base.metadata.create_all(e)
    return PaperBook(e, lambda: NOW, lambda: D("1"))


def test_the_base_value_can_change_without_touching_trades(book):
    row = book.open_trade("AAA", "long", "swing", D("50"), D("48"), D("54"), "search", qty=10)
    book.set_base(D("30000"))
    v = book.view({})
    assert v["start_balance"] == D("30000") and len(v["open"]) == 1 and v["cash"] == D("30000") - D("500") and v["open"][0]["id"] == row["id"]
    with pytest.raises(ValueError):
        book.set_base(D("10"))


def test_selling_all_and_resetting_returns_the_account_to_its_base(book):
    book.set_base(D("25000"))
    row = book.open_trade("AAA", "long", "swing", D("50"), D("48"), D("54"), "search", qty=10)
    book.close_trade(row["id"], D("52"), "override")
    book.open_trade("BBB", "long", "swing", D("20"), D("19"), D("22"), "search", qty=5)
    book.reset(book.base())
    v = book.view({})
    assert v["equity"] == D("25000") and v["open"] == [] and v["closed"] == []


@pytest.mark.asyncio
async def test_a_trade_you_sold_yourself_is_not_judged_by_the_post_mortem():
    mine = {**trade(minutes=2), "state": "override"}

    async def minute(symbols, start, end):
        return {"AAA": bars("AAA", flat(2) + [(97.5, 100), (97, 98)] + [(94, 97)] * 3), "SPY": SPY}

    async def daily(symbols, now):
        return {"AAA": DAILY, "SPY": SPY_DAILY}

    pm = PostMortem({"autopilot": lambda: [], "practice": lambda: [mine]}, minute, daily, lambda b, i: {}, lambda: datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc))
    assert await pm.reviews() == []


def test_the_sell_and_reset_endpoints(demo_client):
    c = demo_client.app.state.container
    c.paper.reset(D("20000"))
    assert demo_client.post("/api/paper/base", json={"balance": "30000"}).json()["start_balance"] == "30000"
    assert demo_client.post("/api/paper/base", json={"balance": "5"}).status_code == 422
    assert demo_client.post("/api/autopilot/base", json={"balance": "25000"}).status_code == 200
    out = demo_client.post("/api/paper/reset")  # no body: back to its current base
    assert out.status_code == 200 and out.json()["equity"] == "30000" and out.json()["open"] == []
