"""General news for the news drawer: world, US, and business headlines from public RSS feeds.

These are not tied to a stock, so they carry no symbols. Each feed is read at most every five
minutes, a feed that fails is skipped, and only headline, link and a short summary are kept."""
from __future__ import annotations

import asyncio
import hashlib
import html
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from mytrader.engine.news import Headline, _short, classify, https_image

log = logging.getLogger(__name__)

FEEDS: dict[str, list[tuple[str, str]]] = {
    "world": [("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"), ("NPR", "https://feeds.npr.org/1004/rss.xml")],
    "us": [("NPR", "https://feeds.npr.org/1003/rss.xml"), ("BBC", "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml")],
    "business": [("NPR", "https://feeds.npr.org/1006/rss.xml"), ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml")],
}
CACHE_FOR = timedelta(minutes=5)
MAX_AGE = timedelta(hours=36)
MAX_BYTES = 1_000_000
PER_FEED = 20

Fetch = Callable[[str], Awaitable[str]]


async def _http_get(url: str) -> str:
    import httpx

    async with httpx.AsyncClient(timeout=8, follow_redirects=True, headers={"User-Agent": "myTrader/1.0"}) as client:
        r = await client.get(url)
        r.raise_for_status()
        if len(r.content) > MAX_BYTES:
            raise ValueError("feed too large")
        return r.text


def _item_image(item) -> str:
    """A picture from media:thumbnail, media:content or an image enclosure, if the feed has one."""
    for el in item.iter():
        tag = el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else ""
        if tag in ("thumbnail", "content", "enclosure"):
            kind = (el.get("type") or el.get("medium") or "image").lower()
            if kind.startswith("image"):
                url = https_image(el.get("url"))
                if url:
                    return url
    return ""


def parse(xml_text: str, source: str, now: datetime) -> list[Headline]:
    """Headlines from one RSS document. Documents that declare entities are refused outright."""
    if "<!ENTITY" in xml_text:
        raise ValueError("unsafe feed")
    root = ET.fromstring(xml_text)
    out: list[Headline] = []
    for item in root.iter("item"):
        title = re.sub(r"\s+", " ", html.unescape(item.findtext("title") or "")).strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link.startswith("https://"):
            continue
        try:
            ts = parsedate_to_datetime(item.findtext("pubDate") or "")
            ts = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if now - ts > MAX_AGE:
            continue
        catalyst, lean = classify(title)
        out.append(Headline(hashlib.sha1(link.encode()).hexdigest()[:16], [], title, source, link, ts, catalyst, lean,
                            _short(item.findtext("description")), _item_image(item)))
        if len(out) >= PER_FEED:
            break
    return out


class GeneralNews:
    def __init__(self, clock: Callable[[], datetime] | None = None, fetch: Fetch | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._fetch = fetch or _http_get
        self._cache: dict[str, tuple[datetime, list[Headline]]] = {}

    async def _one(self, source: str, url: str, now: datetime) -> list[Headline]:
        try:
            return parse(await self._fetch(url), source, now)
        except Exception as exc:  # noqa: BLE001 - a feed that fails is left out, not fatal
            log.warning("News feed %s unavailable: %s", source, type(exc).__name__)
            return []

    async def get(self, category: str) -> list[Headline]:
        """Newest first. `category` is world, us or business; anything else gives []."""
        feeds = FEEDS.get(category)
        if not feeds:
            return []
        now = self._clock()
        hit = self._cache.get(category)
        if hit and now - hit[0] < CACHE_FOR:
            return hit[1]
        parts = await asyncio.gather(*(self._one(src, url, now) for src, url in feeds))
        rows = {h.id: h for part in parts for h in part}
        out = sorted(rows.values(), key=lambda h: h.ts, reverse=True)
        self._cache[category] = (now, out)
        return out
