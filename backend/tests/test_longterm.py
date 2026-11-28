import pytest

from decimal import Decimal as D

from mytrader.engine.longterm import ETFS, STOCKS, LongTermScreen, _rank, plan_for, score_etf, score_stock
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures

GREAT = {"longName": "Great Co", "sector": "Technology", "currentPrice": 100, "twoHundredDayAverage": 90, "profitMargins": 0.30,
         "returnOnEquity": 0.30, "revenueGrowth": 0.15, "earningsGrowth": 0.20, "debtToEquity": 30, "freeCashflow": 1e9, "forwardPE": 18, "beta": 0.9}
WEAK = {**GREAT, "longName": "Weak Co", "profitMargins": 0.02, "returnOnEquity": 0.03, "revenueGrowth": -0.05, "earningsGrowth": -0.2,
        "debtToEquity": 300, "freeCashflow": -5, "forwardPE": 60, "beta": 2.0, "twoHundredDayAverage": 120}
ETF = {"longName": "Cheap Index ETF", "category": "Large Blend", "regularMarketPrice": 50, "twoHundredDayAverage": 45, "netExpenseRatio": 0.03,
       "totalAssets": 100e9, "fiveYearAverageReturn": 0.15, "trailingPE": 19, "yield": 0.012}


def test_a_profitable_low_debt_company_scores_full_marks_and_a_weak_one_near_zero_with_flags():
    good, bad = score_stock(GREAT), score_stock(WEAK)
    assert good["score"] == 100 and good["flags"] == []
    assert bad["score"] <= 5
    assert "Trading below its 200-day average" in bad["flags"] and "Carries a lot of debt" in bad["flags"]
    assert any(f.startswith("Debt to equity 0.30") for f in good["facts"])
    assert score_stock({"currentPrice": 10}) is None  # no profit data, no score


def test_an_etf_is_scored_on_cost_size_record_valuation_and_trend():
    assert score_etf(ETF)["score"] == 100
    pricey = score_etf({**ETF, "netExpenseRatio": 0.75, "totalAssets": 0.5e9, "fiveYearAverageReturn": 0.02, "trailingPE": 35, "regularMarketPrice": 40})
    assert pricey["score"] == 0 and "Small fund" in pricey["flags"]
    assert score_etf({"regularMarketPrice": 10}) is None


def test_the_top_five_never_has_more_than_two_from_one_group():
    rows = [{"symbol": s, "score": 100 - i, "group": g} for i, (s, g) in enumerate([("A", "Tech"), ("B", "Tech"), ("C", "Tech"), ("D", "Health"), ("E", "Tech"), ("F", "Energy"), ("G", "Health"), ("H", "Health")])]
    out = [r["symbol"] for r in _rank(rows)]
    assert out == ["A", "B", "D", "F", "G"]


@pytest.mark.asyncio
async def test_the_screen_ranks_both_lists_skips_failures_and_caches():
    calls = []

    def fetch(symbol):
        calls.append(symbol)
        if symbol == STOCKS[0]:
            raise RuntimeError("down")
        return ETF if symbol in ETFS else (GREAT if symbol == STOCKS[1] else WEAK)

    screen = LongTermScreen(fetch)
    v = await screen.view()
    assert v["stocks"][0]["symbol"] == STOCKS[1] and v["etfs"] and "not investment advice" in v["note"]
    assert STOCKS[0] not in [r["symbol"] for r in v["stocks"]] and v["screened"] > 50
    n = len(calls)
    await screen.view()
    assert len(calls) == n  # served from the cache


def test_the_api_returns_the_screen(demo_client):
    demo_client.app.state.container.longterm = LongTermScreen(lambda s: ETF if s in ETFS else GREAT)
    r = demo_client.get("/api/longterm")
    assert r.status_code == 200 and r.json()["stocks"][0]["score"] == 100 and len(r.json()["etfs"]) <= 5


def test_entry_follows_the_trend_and_the_target_is_the_analyst_average():
    base = {"fiftyDayAverage": 100, "twoHundredDayAverage": 90, "targetMeanPrice": 130, "targetLowPrice": 100, "targetHighPrice": 160, "numberOfAnalystOpinions": 30}
    near = plan_for(base, 101, etf=False)
    assert near["status"] == "buy_zone" and near["entry_high"] == D("101.00") and near["entry_low"] == D("98.00")
    assert near["target"] == D("130.00") and "30 analysts" in near["target_note"] and near["upside_pct"] == D("28.71")
    assert near["review_below"] == D("81.00")  # 10% under the 200-day average
    stretched = plan_for(base, 120, etf=False)
    assert stretched["status"] == "wait_pullback" and stretched["entry_low"] == D("98.00") and stretched["entry_high"] == D("102.00")
    weak = plan_for(base, 85, etf=False)
    assert weak["status"] == "wait_trend" and weak["entry_low"] == D("90.00")


def test_no_target_when_analysts_see_it_below_the_price_and_a_fund_uses_its_own_record():
    assert plan_for({"fiftyDayAverage": 100, "twoHundredDayAverage": 90, "targetMeanPrice": 95}, 101, etf=False)["target"] is None
    fund = plan_for({"fiftyDayAverage": 100, "twoHundredDayAverage": 90, "fiveYearAverageReturn": 0.10}, 100, etf=True)
    assert fund["target"] == D("110.00") and "not a forecast" in fund["target_note"]


def test_time_to_target_uses_the_analysts_horizon_and_the_pace_it_has_actually_run_at():
    from mytrader.engine.longterm import months_to_target

    assert months_to_target(121, 100, 0.10) == 24  # 21% more at 10% a year is two years
    assert months_to_target(110, 100, 0.20) == 6
    assert months_to_target(110, 100, -0.05) is None and months_to_target(95, 100, 0.1) is None and months_to_target(None, 100, 0.1) is None
    p = plan_for({"fiftyDayAverage": 100, "twoHundredDayAverage": 90, "targetMeanPrice": 121, "numberOfAnalystOpinions": 10}, 100, etf=False)
    assert p["time"]["analyst_months"] == 12 and p["time"]["pace_months"] is None  # the pace is added once known
    fund = plan_for({"fiftyDayAverage": 100, "twoHundredDayAverage": 90, "fiveYearAverageReturn": 0.10, "threeYearAverageReturn": 0.20}, 100, etf=True)
    assert fund["time"]["analyst_months"] is None and fund["time"]["pace_months"] == 12 and fund["time"]["pace_pct"] == D("10.00")  # the target is a year of its own five-year pace
    assert fund["time"]["pace_label"] == "5-year"


@pytest.mark.asyncio
async def test_the_five_shown_companies_get_a_pace_based_time():
    def fetch(symbol):
        return ETF if symbol in ETFS else {**GREAT, "targetMeanPrice": 121, "numberOfAnalystOpinions": 9, "fiftyDayAverage": 100}

    screen = LongTermScreen(fetch, history=lambda s: 0.10)
    v = await screen.view()
    t = v["stocks"][0]["plan"]["time"]
    assert t["analyst_months"] == 12 and t["pace_months"] is not None and t["pace_pct"] == D("10.00")
