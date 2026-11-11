import asyncio
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from mytrader.db import Base, make_engine
from mytrader.models import AccountSnapshot
from mytrader.portfolio.accounts import AccountBook, mask

clock = {"now": datetime(2026, 11, 4, 15, 0, tzinfo=timezone.utc)}


def snap(a, eq):
    return AccountSnapshot(a, D(eq), D(0), clock["now"])


@pytest.fixture
def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    clock["now"] = datetime(2026, 11, 4, 15, 0, tzinfo=timezone.utc)
    return AccountBook(e, lambda: clock["now"])


def test_day_change_is_equity_against_the_last_recorded_day_and_splits_realized(book):
    book.record([snap("111111", "30000"), snap("222222", "10000")], {"111111": D(0), "222222": D(0)})
    clock["now"] = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
    book.record([snap("111111", "30300"), snap("222222", "10100")], {"111111": D("100"), "222222": D("40")})
    v = book.view()
    a = next(x for x in v["accounts"] if x["id"] == mask("111111"))
    assert a["day_change"] == D("300") and a["realized"] == D("100") and a["unrealized"] == D("200")
    assert v["all"]["equity"] == D("40400") and v["all"]["day_change"] == D("400")
    assert v["all"]["day_pct"] == D("1.00")


def test_classifying_accounts_groups_them_and_builds_the_day_trading_calendar(book):
    book.record([snap("111111", "30000"), snap("222222", "10000")], {"111111": D("50"), "222222": D("-20")})
    book.set_kind(mask("222222"), "day")
    v = book.view()
    assert v["day"]["count"] == 1 and v["regular"]["count"] == 1 and v["day"]["equity"] == D("10000")
    assert v["calendar"] == [{"day": "2026-11-04", "pnl": D("-20"), "pct": D("-0.20")}]
    assert v["month_gain"] == D("-20")


def test_an_account_can_be_marked_practice(book):
    book.record([snap("111111", "30000"), snap("222222", "10000")], None)
    book.set_kind(mask("222222"), "practice")
    v = book.view()
    assert next(a for a in v["accounts"] if a["id"] == mask("222222"))["kind"] == "practice"
    assert v["practice"]["count"] == 1 and v["practice"]["equity"] == D("10000")
    assert v["regular"]["count"] == 1


def test_unknown_account_or_kind_is_rejected(book):
    book.record([snap("111111", "1")], None)
    with pytest.raises(ValueError):
        book.set_kind("••••9999", "day")
    with pytest.raises(ValueError):
        book.set_kind(mask("111111"), "other")


def test_backfill_fills_earlier_days_once(book):
    book.record([snap("111111", "1000")], None)
    book.set_kind(mask("111111"), "day")
    calls = []

    async def fetch(d):
        calls.append(d)
        return {"111111": D("10")}

    asyncio.run(book.backfill(["111111"], fetch))
    asyncio.run(book.backfill(["111111"], fetch))
    assert [d.isoformat() for d in calls] == ["2026-11-02", "2026-11-03"]
    assert book.view()["month_gain"] == D("20")


def test_a_new_account_is_flagged_until_you_classify_it(book):
    book.record([snap("111111", "30000")], {"111111": D(0)})
    assert book.view()["accounts"][0]["is_new"] is True
    book.set_kind(mask("111111"), "regular")
    assert book.view()["accounts"][0]["is_new"] is False


def test_an_account_can_be_named_and_the_name_cleared(book):
    book.record([snap("111111", "30000")], {"111111": D(0)})
    book.set_name(mask("111111"), "  Roth day account ")
    assert book.view()["accounts"][0]["name"] == "Roth day account"
    book.set_name(mask("111111"), "")
    assert book.view()["accounts"][0]["name"] is None
    with pytest.raises(ValueError):
        book.set_name("••••0000", "x")
