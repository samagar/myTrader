import asyncio
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from mytrader.ai.ledger import AiLedger
from mytrader.ai.opinion import MODEL, Opinion, SecondOpinion, _Verdict
from mytrader.config import Settings
from mytrader.db import Base, make_engine
from mytrader.engine.risk import RiskPlan
from mytrader.engine.score import Check, Scored
from mytrader.engine.setups import Trigger
from mytrader.engine.signals import SignalStore

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)
S = Settings()


@pytest.fixture
def db(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return e


@pytest.fixture
def store(db):
    return SignalStore(db, lambda: NOW)


def add(store, symbol="AAA"):
    plan = RiskPlan(D("100"), D("100.5"), D("99"), D("103"), D("2"), 211, D("316"), NOW + timedelta(minutes=15), D("101"), [])
    return store.add(symbol, Trigger("orb_long", "intraday", "long", D(100), D(99), ["r"]), plan, Scored(86, [Check(True, "ok")]), True)


class Messages:
    def __init__(self, parsed=_Verdict(verdict="agree", reasoning="Clean break."), stop="end_turn", error=None, wait=None):
        self.parsed, self.stop, self.error, self.wait, self.calls = parsed, stop, error, wait, []

    async def parse(self, **kw):
        self.calls.append(kw)
        if self.wait is not None:
            await self.wait.wait()
        if self.error is not None:
            raise self.error
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop,
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def make(db, store, messages=None, settings=S, client=True):
    m = messages or Messages()
    c = SimpleNamespace(messages=m) if client else None
    return SecondOpinion(c, AiLedger(db, settings, lambda: NOW), store, settings), m


async def test_review_returns_the_verdict_and_saves_it(db, store):
    o, _ = make(db, store)
    s = add(store)
    assert await o.review(s, {}) == Opinion("agree", "Clean break.")
    got = store.today()[0]
    assert got.opinion_verdict == "agree" and got.opinion_text == "Clean break."


async def test_review_uses_sonnet(db, store):
    o, m = make(db, store)
    await o.review(add(store), {})
    assert m.calls[0]["model"] == "claude-sonnet-5-5" == MODEL


async def test_review_records_usage_in_the_ledger(db, store):
    o, _ = make(db, store)
    await o.review(add(store), {})
    totals = AiLedger(db, S, lambda: NOW).totals()
    assert totals.by_feature["signal_opinion"] == D("0.003")  # 1000 in at $2, 100 out at $10 per million


async def test_paused_budget_makes_no_call(db, store):
    settings = Settings(ai={"monthly_budget_usd": "0"})
    o, m = make(db, store, settings=settings)
    assert await o.review(add(store), {}) is None and m.calls == []


async def test_daily_cap_of_20(db, store):
    o, m = make(db, store)
    for i in range(21):
        await o.review(add(store, f"S{i}"), {})
    assert len(m.calls) == 20


async def test_on_demand_review_ignores_the_cap(db, store):
    o, m = make(db, store)
    for i in range(20):
        await o.review(add(store, f"S{i}"), {})
    await o.review(add(store, "EXTRA"), {}, auto=False)
    assert len(m.calls) == 21


async def test_no_key_returns_none(db, store):
    o, _ = make(db, store, client=False)
    assert await o.review(add(store), {}) is None


async def test_bad_output_returns_none(db, store):
    o, _ = make(db, store, Messages(parsed=None))
    assert await o.review(add(store), {}) is None


async def test_refusal_returns_none(db, store):
    o, _ = make(db, store, Messages(parsed=None, stop="refusal"))
    assert await o.review(add(store), {}) is None


async def test_api_failure_returns_none(db, store):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    o, _ = make(db, store, Messages(error=anthropic.APIConnectionError(request=request)))
    assert await o.review(add(store), {}) is None


async def test_prompt_has_no_account_or_equity(db, store):
    o, m = make(db, store)
    await o.review(add(store), {"rvol": "3.1", "atr": "5", "vwap": "100", "regime": "Trend up"})
    prompt = json.dumps(m.calls[0]["messages"]) + m.calls[0].get("system", "")
    assert "AAA" in prompt and "3.1" in prompt
    for private in ("211", "316", "equity", "account", "shares"):
        assert private not in prompt.lower()


async def test_slow_review_does_not_block_scan(db):
    from tests.test_engine import GOOD, SCAN, allow, build

    allow(db, GOOD)
    wait = asyncio.Event()
    e = build(db)
    o, m = make(db, e._store, Messages(wait=wait))
    e._opinion = o
    e._settings = Settings(signals={"opinion_score": 0})
    made = await asyncio.wait_for(e.scan(SCAN), 2)  # returns with the review still waiting
    assert len(made) == 1 and len(e._reviews) == 1
    wait.set()
    await asyncio.gather(*e._reviews)
    assert e._store.today()[0].opinion_verdict == "agree"


def test_record_compares_agreed_and_disagreed(store):
    a, b = add(store, "A"), add(store, "B")
    store.set_opinion(a.id, "agree", "x")
    store.set_opinion(b.id, "disagree", "y")
    for symbol, price in (("A", "103"), ("B", "99")):
        store.resolve_tick(symbol, D("100.2"), NOW + timedelta(minutes=1))
        store.resolve_tick(symbol, D(price), NOW + timedelta(minutes=2))
    assert store.record(verdict="agree").win_rate == D(1)
    assert store.record(verdict="disagree").win_rate == D(0)
