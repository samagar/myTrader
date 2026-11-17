"""What is coming up: the next IPOs, earnings and market-wide events, a few of each, soonest first.

All three come from Nasdaq's free public calendars. Nothing here trades or advises; it is a dated list.
Earnings are ranked with your own stocks first, then by company size; IPOs by deal size; market-wide
events by how much they usually move the market. Each answer is kept a few hours, a day or month that
fails to load is skipped, and nothing is invented when a feed is down."""
from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
BASE = "https://api.nasdaq.com/api"
CACHE_FOR = timedelta(hours=3)
PER_KIND = 5
MAX_DAYS = 30

GetJson = Callable[[str], Awaitable[dict]]

# (pattern, weight, group). A group shows once, under its best-ranked name.
MACRO: list[tuple[re.Pattern, int, str]] = [
    (re.compile(r"interest rate decision", re.I), 10, "rate"),
    (re.compile(r"\b(cpi|inflation rate)\b", re.I), 9, "cpi"),
    (re.compile(r"nonfarm payrolls", re.I), 9, "jobs"),
    (re.compile(r"^unemployment rate", re.I), 8, "unemployment"),
    (re.compile(r"^fed chair .* speaks", re.I), 8, "chair"),
    (re.compile(r"pce price", re.I), 7, "pce"),
    (re.compile(r"^gdp$", re.I), 7, "gdp"),
    (re.compile(r"^retail sales$", re.I), 7, "retail"),
    (re.compile(r"^ppi", re.I), 7, "ppi"),
    (re.compile(r"fomc meeting minutes", re.I), 7, "minutes"),
    (re.compile(r"ism (non-)?manufacturing pmi", re.I), 6, "ism"),
    (re.compile(r"jolts job openings", re.I), 6, "jolts"),
    (re.compile(r"^united states - .*(thanksgiving|christmas|early close|closed|independence|new year)", re.I), 6, "holiday"),
    (re.compile(r"cb consumer confidence", re.I), 5, "confidence"),
]


async def _http_get_json(url: str) -> dict:
    import httpx

    async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.json()


def _money(text: str | None) -> int:
    digits = re.sub(r"[^0-9]", "", (text or "").split(".")[0])
    return int(digits) if digits else 0


def _clean(text: str | None) -> str:
    return html.unescape(text or "").replace("\xa0", " ").strip()


def _us_date(text: str | None) -> date | None:
    try:
        return datetime.strptime((text or "").strip(), "%m/%d/%Y").date()
    except ValueError:
        return None


def _weekdays(start: date, days: int) -> list[date]:
    return [d for d in (start + timedelta(i) for i in range(days + 1)) if d.weekday() < 5]


def _label(n: int) -> str:
    for size, unit in ((10**12, "T"), (10**9, "B"), (10**6, "M")):
        if n >= size:
            return f"${n / size:.1f}{unit}".replace(".0", "")
    return f"${n:,}"


def macro_events(rows: list[dict], day: date) -> list[dict]:
    """The market-moving United States events among one day's rows."""
    out = []
    for r in rows:
        if r.get("country") != "United States":
            continue
        name = (r.get("eventName") or "").strip()
        for pattern, weight, group in MACRO:
            if pattern.search(name):
                at = ""
                try:  # the feed labels its times GMT but they are New York time (8:30 for jobs, 14:00 for the Fed)
                    hh, mm = (r.get("gmt") or "").split(":")[:2]
                    at = datetime(day.year, day.month, day.day, int(hh), int(mm)).strftime("%-I:%M %p")
                except ValueError:
                    pass
                vals = [(k, _clean(r.get(f))) for k, f in (("forecast", "consensus"), ("prior", "previous"))]
                extra = [f"{k} {v}" for k, v in vals if v]
                out.append({"date": day.isoformat(), "time": at, "kind": "macro", "title": name,
                            "detail": " · ".join(extra), "weight": weight, "group": group, "has_forecast": bool(vals[0][1])})
                break
    return out


def pick_macro(events: list[dict], n: int = PER_KIND) -> list[dict]:
    """The `n` biggest events, one per group, shown soonest first."""
    best: dict[str, dict] = {}
    for e in sorted(events, key=lambda e: (-e["weight"], e["date"], not e["has_forecast"], e["time"])):
        best.setdefault(e["group"] + e["date"], e)
    chosen = sorted(best.values(), key=lambda e: (-e["weight"], e["date"]))[:n]
    return [{k: v for k, v in e.items() if k not in ("weight", "group", "has_forecast")} for e in sorted(chosen, key=lambda e: (e["date"], e["time"]))]


def earnings_rows(rows: list[dict], day: date, mine: set[str]) -> list[dict]:
    out = []
    for r in rows:
        sym = (r.get("symbol") or "").strip().upper()
        if not sym:
            continue
        slot = (r.get("time") or "").replace("time-", "")
        when = {"pre-market": "before the open", "after-hours": "after the close"}.get(slot, "")
        cap = _money(r.get("marketCap"))
        est = (r.get("epsForecast") or "").strip()
        out.append({"date": day.isoformat(), "time": when, "kind": "earnings", "symbol": sym, "title": r.get("name") or sym,
                    "detail": " · ".join(x for x in (f"{_label(cap)} company" if cap else "", f"EPS forecast {est}" if est else "") if x),
                    "mine": sym in mine, "cap": cap})
    return out


def pick_earnings(events: list[dict], n: int = PER_KIND) -> list[dict]:
    """Your own stocks first, then the biggest companies, shown soonest first."""
    chosen = sorted(events, key=lambda e: (not e["mine"], -e["cap"], e["date"]))[:n]
    return [{k: v for k, v in e.items() if k != "cap"} for e in sorted(chosen, key=lambda e: (e["date"], not e["mine"], -e["cap"]))]


def ipo_rows(rows: list[dict], start: date, end: date) -> list[dict]:
    out = []
    for r in rows:
        day = _us_date(r.get("expectedPriceDate"))
        if day is None or not start <= day <= end:
            continue
        sym = (r.get("proposedTickerSymbol") or "").strip().upper()
        size = _money(r.get("dollarValueOfSharesOffered"))
        price = (r.get("proposedSharePrice") or "").strip()
        out.append({"date": day.isoformat(), "time": "", "kind": "ipo", "symbol": sym, "title": r.get("companyName") or sym,
                    "detail": " · ".join(x for x in (f"${price}" if price else "", f"raising {_label(size)}" if size else "", r.get("proposedExchange") or "") if x),
                    "size": size})
    return out


def pick_ipos(events: list[dict], n: int = PER_KIND) -> list[dict]:
    chosen = sorted(events, key=lambda e: -e["size"])[:n]
    return [{k: v for k, v in e.items() if k != "size"} for e in sorted(chosen, key=lambda e: (e["date"], -e["size"]))]


class Calendar:
    def __init__(self, clock: Callable[[], datetime], get: GetJson = _http_get_json):
        self.clock = clock
        self.get = get
        self._cache: dict[int, tuple[datetime, dict]] = {}

    async def _safe(self, path: str) -> dict:
        try:
            return (await self.get(f"{BASE}{path}")).get("data") or {}
        except Exception as e:  # a feed that fails is skipped, the rest still show
            log.warning("calendar feed %s failed: %s", path.split("?")[0], e)
            return {}

    async def _each(self, path: str, days: Iterable[date]) -> list[tuple[date, dict]]:
        gate = asyncio.Semaphore(6)

        async def one(d: date) -> tuple[date, dict]:
            async with gate:
                return d, await self._safe(f"{path}?date={d.isoformat()}")

        return list(await asyncio.gather(*(one(d) for d in days)))

    async def upcoming(self, mine: Iterable[str], days: int = 7) -> dict:
        days = min(max(days, 1), MAX_DAYS)
        now = self.clock()
        hit = self._cache.get(days)
        mine_set = {s.upper() for s in mine}
        if hit and now - hit[0] < CACHE_FOR and hit[1].get("_mine") == sorted(mine_set):
            return {k: v for k, v in hit[1].items() if k != "_mine"}
        today = now.astimezone(NY).date()
        end = today + timedelta(days=days)
        week = _weekdays(today, days)
        months = sorted({f"{d.year}-{d.month:02d}" for d in (today, end)})
        macro_days, earn_days, ipo_months = await asyncio.gather(
            self._each("/calendar/economicevents", week),
            self._each("/calendar/earnings", week),
            asyncio.gather(*(self._safe(f"/ipo/calendar?date={m}") for m in months)),
        )
        macro = [e for d, data in macro_days for e in macro_events(data.get("rows") or [], d)]
        macro = [e for e in macro if today.isoformat() <= e["date"] <= end.isoformat()]
        earn = [e for d, data in earn_days for e in earnings_rows(data.get("rows") or [], d, mine_set)]
        ipos = [e for data in ipo_months for e in ipo_rows(((data.get("upcoming") or {}).get("upcomingTable") or {}).get("rows") or [], today, end)]
        out = {"as_of": now.isoformat(), "days": days, "macro": pick_macro(macro), "earnings": pick_earnings(earn), "ipos": pick_ipos(ipos)}
        if macro or earn or ipos:  # an all-empty answer is likely a failed fetch, so do not keep it
            self._cache[days] = (now, {**out, "_mine": sorted(mine_set)})
        return out
