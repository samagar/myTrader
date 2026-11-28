import asyncio
from datetime import date, datetime, timezone

from mytrader.engine.calendar import Calendar, earnings_rows, ipo_rows, macro_events, pick_earnings, pick_ipos, pick_macro

NOW = datetime(2026, 11, 17, 15, 0, tzinfo=timezone.utc)  # Tuesday 10:00 New York


def test_macro_keeps_big_us_events_with_their_new_york_time():
    rows = [
        {"country": "United States", "eventName": "Fed Interest Rate Decision", "gmt": "14:00", "consensus": "3.75%", "previous": "4.00%"},
        {"country": "United States", "eventName": "Redbook", "gmt": "12:55"},
        {"country": "Japan", "eventName": "Fed Interest Rate Decision", "gmt": "03:00"},
        {"country": "United States", "eventName": "FOMC Meeting Minutes", "gmt": "14:00", "consensus": " ", "previous": "&nbsp;"},
    ]
    out = macro_events(rows, date(2026, 12, 10))
    assert [e["title"] for e in out] == ["Fed Interest Rate Decision", "FOMC Meeting Minutes"]
    assert out[1]["detail"] == ""
    assert out[0]["time"] == "2:00 PM" and out[0]["date"] == "2026-12-10" and "forecast 3.75%" in out[0]["detail"] and "prior 4.00%" in out[0]["detail"]


def test_macro_picks_the_biggest_few_soonest_first():
    evs = [{"date": f"2026-11-{18 + i}", "time": "8:30 AM", "kind": "macro", "title": t, "detail": "", "weight": w, "group": t, "has_forecast": True}
           for i, (t, w) in enumerate([("Low", 5), ("Rate", 10), ("Jobs", 9), ("CPI", 9), ("GDP", 7), ("PPI", 7), ("ISM", 6)])]
    got = [e["title"] for e in pick_macro(evs)]
    assert got == ["Rate", "Jobs", "CPI", "GDP", "PPI"]
    assert "Low" not in got and "ISM" not in got
    assert got == [e["title"] for e in sorted(pick_macro(evs), key=lambda e: e["date"])]


def test_earnings_put_my_stocks_first_then_the_biggest():
    rows = [
        {"symbol": "BIG", "name": "Big Co", "marketCap": "$900,000,000,000", "time": "time-after-hours", "epsForecast": "$1.00"},
        {"symbol": "MINE", "name": "My Co", "marketCap": "$1,000,000", "time": "time-pre-market"},
        {"symbol": "MID", "name": "Mid Co", "marketCap": "$5,000,000,000"},
    ]
    ev = earnings_rows(rows, date(2026, 11, 18), {"MINE"})
    top = pick_earnings(ev, 2)
    assert {e["symbol"] for e in top} == {"MINE", "BIG"}
    mine = next(e for e in top if e["symbol"] == "MINE")
    assert mine["mine"] and mine["time"] == "before the open"
    assert "cap" not in mine


def test_ipos_inside_the_window_ranked_by_deal_size():
    rows = [
        {"proposedTickerSymbol": "AAA", "companyName": "Small", "proposedSharePrice": "10.00", "expectedPriceDate": "11/19/2026", "dollarValueOfSharesOffered": "$20,000,000"},
        {"proposedTickerSymbol": "BBB", "companyName": "Large", "proposedSharePrice": "70.00-78.00", "expectedPriceDate": "11/20/2026", "dollarValueOfSharesOffered": "$2,000,000,000"},
        {"proposedTickerSymbol": "CCC", "companyName": "Later", "expectedPriceDate": "12/30/2026", "dollarValueOfSharesOffered": "$9,000,000,000"},
        {"proposedTickerSymbol": "DDD", "companyName": "NoDate", "expectedPriceDate": "", "dollarValueOfSharesOffered": "$1"},
    ]
    got = pick_ipos(ipo_rows(rows, date(2026, 11, 17), date(2026, 11, 24)), 1)
    assert [e["symbol"] for e in got] == ["BBB"] and "raising $2B" in got[0]["detail"]


def test_a_feed_that_fails_is_skipped_and_the_rest_still_show():
    async def get(url: str) -> dict:
        if "/ipo/" in url:
            raise RuntimeError("down")
        if "/earnings" in url and url.endswith("2026-11-18"):
            return {"data": {"rows": [{"symbol": "TGT", "name": "Target", "marketCap": "$70,000,000,000"}]}}
        return {"data": {"rows": []}}

    out = asyncio.run(Calendar(lambda: NOW, get).upcoming([], 7))
    assert out["ipos"] == [] and out["macro"] == []
    assert [e["symbol"] for e in out["earnings"]] == ["TGT"]


def test_answers_are_kept_for_a_few_hours_and_an_empty_answer_is_not():
    calls = []

    async def get(url: str) -> dict:
        calls.append(url)
        return {"data": {"rows": [{"symbol": "TGT", "name": "T", "marketCap": "$1"}]}} if "/earnings" in url else {"data": {}}

    cal = Calendar(lambda: NOW, get)
    asyncio.run(cal.upcoming([], 7))
    n = len(calls)
    asyncio.run(cal.upcoming([], 7))
    assert len(calls) == n  # second call served from the cache

    empty_calls = []

    async def none(url: str) -> dict:
        empty_calls.append(url)
        return {"data": {}}

    cal2 = Calendar(lambda: NOW, none)
    asyncio.run(cal2.upcoming([], 7))
    first = len(empty_calls)
    asyncio.run(cal2.upcoming([], 7))
    assert len(empty_calls) == 2 * first
