"""Headlines per stock, tagged by keyword rules. No AI: a catalyst and a lean (bullish, bearish
or neutral) come from the wording, so it is fast, free and explainable."""
from __future__ import annotations

import asyncio
import logging
import html
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)

# (catalyst, lean, words). First match sets the catalyst; every match adds to the lean.
RULES: list[tuple[str, int, tuple[str, ...]]] = [
    ("Upgrade", 2, ("upgrade", "raised to buy", "initiated with buy", "initiates coverage with buy", "price target raised", "raises price target", "outperform")),
    ("Downgrade", -2, ("downgrade", "cut to sell", "price target cut", "lowers price target", "underperform")),
    ("Earnings", 0, ("earnings", "eps", "quarterly results", "q1 ", "q2 ", "q3 ", "q4 ")),
    ("Guidance", 0, ("guidance", "outlook", "forecast")),
    ("Beat", 2, ("beats", "tops estimates", "above estimates", "record revenue", "raises guidance", "raises outlook", "raised guidance", "surges", "soars", "jumps")),
    ("Miss", -2, ("misses", "below estimates", "cuts guidance", "lowers guidance", "cut guidance", "plunges", "tumbles", "slides", "sinks")),
    ("FDA", 0, ("fda", "phase 3", "phase 2", "clinical trial")),
    ("Approval", 2, ("approval", "approved", "clears", "positive data", "met primary endpoint")),
    ("Rejection", -2, ("rejects", "rejected", "complete response letter", "failed to meet", "halts trial")),
    ("Deal", 0, ("acquire", "acquisition", "merger", "buyout", "takeover")),
    ("Contract", 2, ("wins contract", "awarded", "partnership", "new contract")),
    ("Legal", -2, ("lawsuit", "sec investigation", "probe", "subpoena", "fraud", "recall", "class action")),
    ("Offering", -2, ("public offering", "stock offering", "share offering", "dilution", "secondary offering")),
    ("Buyback", 2, ("buyback", "repurchase", "special dividend", "raises dividend")),
    ("Leadership", 0, ("ceo", "cfo", "resigns", "steps down")),
]
MAX_AGE = timedelta(hours=48)
CACHE_OPEN = timedelta(minutes=2)  # stock news is read this often while the market is open
CACHE_CLOSED = timedelta(minutes=20)  # and this often when it is shut


def cache_for(now: datetime) -> timedelta:
    from mytrader.portfolio.calendar import is_market_open

    return CACHE_OPEN if is_market_open(now) else CACHE_CLOSED


@dataclass(frozen=True)
class Headline:
    id: str
    symbols: list[str]
    title: str
    source: str
    url: str
    ts: datetime
    catalyst: str | None
    lean: str  # bullish | bearish | neutral
    summary: str = ""
    image: str = ""  # a picture for the story, https only


def https_image(url: object) -> str:
    u = str(url or "").strip()
    return u if u.startswith("https://") and len(u) <= 500 else ""


def classify(title: str) -> tuple[str | None, str]:
    text = f" {title.lower()} "
    catalyst, score = None, 0
    for name, lean, words in RULES:
        if any(w in text for w in words):
            catalyst = catalyst or name
            score += lean
    return catalyst, "bullish" if score > 0 else "bearish" if score < 0 else "neutral"


def symbol_lean(headlines: list[Headline]) -> float:
    """-1..+1 from the recent headlines about one stock; newer ones count more."""
    if not headlines:
        return 0.0
    now = max(h.ts for h in headlines)
    total = 0.0
    for h in headlines:
        weight = 1.0 if now - h.ts < timedelta(hours=12) else 0.5
        total += weight * {"bullish": 1, "bearish": -1, "neutral": 0}[h.lean]
    return max(-1.0, min(1.0, total / 2))


def _short(text: str | None, limit: int = 220) -> str:
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _alpaca_image(images) -> str:
    """The story's picture from Alpaca's news, preferring a small size."""
    best = ""
    for im in images or []:
        url = https_image(getattr(im, "url", None) if not isinstance(im, dict) else im.get("url"))
        size = getattr(im, "size", None) if not isinstance(im, dict) else im.get("size")
        if url and (size == "small" or not best):
            best = url
    return best


class NewsFeed:
    """Alpaca's news for a set of symbols, cached for a few minutes."""

    def __init__(self, key: str, secret: str, clock: Callable[[], datetime] | None = None,
                 on_fetch: Callable[[list[Headline]], None] | None = None) -> None:
        self._key, self._secret, self._on_fetch = key, secret, on_fetch
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._cache: dict[str, tuple[datetime, list[Headline]]] = {}
        self._client = None

    def _fetch(self, symbols: list[str] | None) -> list[Headline]:
        from alpaca.data.historical.news import NewsClient
        from alpaca.data.requests import NewsRequest

        if self._client is None:
            self._client = NewsClient(self._key, self._secret)
        now = self._clock()
        req = NewsRequest(symbols=",".join(symbols) if symbols else None,
                          start=now - (MAX_AGE if symbols else timedelta(hours=18)), limit=50, sort="desc",
                          include_content=False)
        news = self._client.get_news(req)
        items = news.data.get("news", []) if hasattr(news, "data") else []
        out = []
        for n in items:
            catalyst, lean = classify(n.headline)
            out.append(Headline(str(n.id), [s for s in n.symbols if re.fullmatch(r"[A-Z.\-]{1,6}", s)],
                                n.headline, n.source or "", n.url or "", n.created_at, catalyst, lean,
                                _short(n.summary), _alpaca_image(getattr(n, "images", None))))
        if self._on_fetch:
            try:
                self._on_fetch(out)
            except Exception:  # noqa: BLE001 - keeping history must never break the live feed
                log.exception("Could not save headlines")
        return out

    async def get(self, symbols: list[str]) -> list[Headline]:
        """Headlines mentioning any of `symbols`, newest first. [] when the source fails."""
        if not self._key:
            return []
        now = self._clock()
        key = ",".join(sorted(set(symbols)))
        hit = self._cache.get(key)
        if hit and now - hit[0] < cache_for(now):
            return hit[1]
        found: dict[str, Headline] = {}
        wanted = sorted(set(symbols))
        for i in range(0, len(wanted), 20):
            try:
                for h in await asyncio.to_thread(self._fetch, wanted[i: i + 20]):
                    found[h.id] = h
            except Exception as exc:  # a failed source leaves the page without news, not broken
                log.warning("News unavailable: %s", type(exc).__name__)
        rows = sorted(found.values(), key=lambda h: h.ts, reverse=True)
        self._cache[key] = (now, rows)
        return rows

    async def trending(self) -> list[Headline]:
        """The market's latest headlines, not tied to your stocks; ones with a catalyst first."""
        now = self._clock()
        hit = self._cache.get("*")
        if hit and now - hit[0] < cache_for(now):
            return hit[1]
        try:
            rows = await asyncio.to_thread(self._fetch, None)
        except Exception as exc:  # noqa: BLE001
            log.warning("Trending news unavailable: %s", type(exc).__name__)
            return []
        rows = [h for h in rows if h.symbols]
        rows.sort(key=lambda h: (h.catalyst is None, -h.ts.timestamp()))
        self._cache["*"] = (now, rows)
        return rows
