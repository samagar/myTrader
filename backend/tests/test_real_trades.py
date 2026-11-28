from datetime import datetime, timezone
from decimal import Decimal

from mytrader.models import ClosedTrade
from mytrader.portfolio.real_trades import RealTrades, to_row

NOW = datetime(2026, 11, 18, 15, 0, tzinfo=timezone.utc)


def trade(side, price, gain, qty="10"):
    return ClosedTrade("ACCT1", "AAA", side, Decimal(qty), Decimal(price), Decimal(gain), NOW)


def test_a_sale_is_a_long_with_the_entry_worked_back():
    r = to_row(trade("sell", "12.00", "20.00"))
    assert (r["side"], r["entry"], r["exit"], r["pnl"], r["pnl_pct"]) == ("long", Decimal("10.00"), Decimal("12.00"), Decimal("20.00"), Decimal("20.00"))


def test_a_buy_covers_a_short():
    r = to_row(trade("buy", "9.00", "10.00"))
    assert (r["side"], r["entry"]) == ("short", Decimal("10.00"))


async def test_reads_once_then_keeps_the_list_and_survives_a_failed_read():
    calls = []

    async def fetch(span):
        calls.append(span)
        if len(calls) == 2:
            raise RuntimeError("down")
        return [trade("sell", "12", "20")]

    clock = [NOW]
    book = RealTrades(fetch, lambda: clock[0])
    assert len(await book.trades()) == 1 and len(await book.trades()) == 1
    assert calls == ["3month"]
    clock[0] = datetime(2026, 11, 18, 15, 10, tzinfo=timezone.utc)
    assert len(await book.trades()) == 1 and book.error  # failed read: last good list, with a note


async def test_without_a_history_source_there_is_nothing():
    book = RealTrades(None, lambda: NOW)
    assert await book.trades() == [] and not book.available
