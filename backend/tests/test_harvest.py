import asyncio
from decimal import Decimal as D

from mytrader.engine.harvest import Lot, find


async def sector(sym):
    return {"AAA": "Technology"}.get(sym)


def run(lots):
    return asyncio.run(find(lots, sector))


def test_only_meaningful_long_losses_are_listed_biggest_first_with_replacements():
    out = run([
        Lot("••••1", "regular", "AAA", D(100), D(50), D(40)),   # -1000, 20%
        Lot("••••1", "regular", "BBB", D(100), D(50), D(49)),   # -100 but 2%: too small a move
        Lot("••••1", "regular", "CCC", D(10), D(50), D(60)),    # gain
        Lot("••••2", "day", "DDD", D(-10), D(50), D(80)),       # short: skipped
    ])
    assert [c["symbol"] for c in out["candidates"]] == ["AAA"]
    c = out["candidates"][0]
    assert c["loss"] == D(1000) and c["replacements"] == ["XLK", "VGT"]
    assert out["skipped_shorts"] == 1 and out["total_loss"] == D(1000)


def test_a_symbol_held_in_two_accounts_warns_about_the_other():
    out = run([Lot("••••1", "regular", "AAA", D(100), D(50), D(40)), Lot("••••2", "day", "AAA", D(5), D(40), D(40))])
    assert any("••••2" in n for n in out["candidates"][0]["notes"])
