from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from mytrader.engine.scanner import Scanner
from mytrader.engine.universe import UniverseMember
from mytrader.models import Quote
from mytrader.providers.base import ProviderError

NOW = datetime(2026, 11, 5, 13, 0, tzinfo=timezone.utc)  # 8:00 ET


def member(symbol, adv="50000000"):
    return UniverseMember(symbol, D(adv), True, True)


def quote(symbol, price, prior):
    return Quote(symbol, D(price), D(prior), NOW)


class Quotes:
    def __init__(self, quotes, bad=()):
        self.quotes, self.bad = {q.symbol: q for q in quotes}, set(bad)

    async def get_quotes(self, symbols):
        if self.bad & set(symbols):
            raise ProviderError("boom")
        return {s: self.quotes[s] for s in symbols if s in self.quotes}


async def movers():
    return ["MOV"]


def scanner(members, quotes=(), held=(), bad=(), get_movers=movers):
    return Scanner(lambda: members, Quotes(quotes, bad), lambda: list(held), get_movers)


async def test_premarket_keeps_gappers_of_3_percent_either_way():
    s = scanner([member("UP"), member("DOWN"), member("FLAT")],
                [quote("UP", "103", "100"), quote("DOWN", "97", "100"), quote("FLAT", "102.9", "100")])
    assert set(await s.premarket()) == {"UP", "DOWN"}


async def test_biggest_gaps_come_first():
    s = scanner([member("A"), member("B")], [quote("A", "103", "100"), quote("B", "110", "100")])
    assert await s.premarket() == ["B", "A"]


async def test_one_bad_symbol_does_not_lose_premarket():
    s = scanner([member("UP"), member("ZYNE^")], [quote("UP", "105", "100")], bad=["ZYNE^"])
    assert await s.premarket() == ["UP"]


async def test_holdings_are_always_in_play():
    s = scanner([member("A")], held=["HELD"])
    assert s.in_play[0] == "HELD"


async def test_in_play_fills_from_the_most_liquid():
    members = [member(f"S{i}", str(1000 + i)) for i in range(80)]
    s = scanner(members)
    play = s.in_play
    assert len(play) == 50 and play[0] == "S79"


async def test_in_play_caps_at_100_plus_holdings():
    members = [member(f"S{i}") for i in range(150)]
    s = scanner(members, [quote(f"S{i}", "110", "100") for i in range(150)], held=["HELD"])
    await s.premarket()
    assert len(s.in_play) == 101 and "HELD" in s.in_play


async def test_movers_join_in_play_and_lead_the_live_set_after_gappers():
    s = scanner([member("A"), member("MOV")], [quote("A", "110", "100")])
    await s.premarket()
    await s.movers()
    assert s.live_set()[:2] == ["A", "MOV"]


async def test_mover_failure_keeps_the_last_list():
    async def boom():
        raise ProviderError("x")

    s = scanner([member("A")], get_movers=boom)
    assert await s.movers() == []


async def test_live_set_limit():
    s = scanner([member(f"S{i}") for i in range(80)])
    assert len(s.live_set(25)) == 25


async def test_nightly_watch_stays_in_play():
    s = scanner([member("A")])
    s.watch(["SWING"])
    assert "SWING" in s.in_play


async def test_movers_outside_the_universe_are_ignored():
    s = scanner([member("A")])
    await s.movers()
    assert "MOV" not in s.in_play


def test_eligible_means_in_the_universe():
    s = scanner([member("A")], held=["HELD"])
    assert s.eligible("A") and not s.eligible("HELD")
