import asyncio
from datetime import datetime, timezone

from mytrader.engine.general_news import GeneralNews, parse

NOW = datetime(2026, 11, 10, 18, 0, tzinfo=timezone.utc)
RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Port strike widens</title><link>https://example.com/a</link><pubDate>Tue, 10 Nov 2026 16:00:00 GMT</pubDate><description>&lt;p&gt;Dockworkers walk out.&lt;/p&gt;</description></item>
<item><title>Old story</title><link>https://example.com/old</link><pubDate>Sat, 01 Nov 2026 16:00:00 GMT</pubDate></item>
<item><title>No https</title><link>http://example.com/x</link><pubDate>Tue, 10 Nov 2026 16:00:00 GMT</pubDate></item>
</channel></rss>"""


def test_parse_keeps_recent_https_items_and_cleans_the_summary():
    rows = parse(RSS, "NPR", NOW)
    assert [h.title for h in rows] == ["Port strike widens"]
    assert rows[0].symbols == [] and rows[0].source == "NPR" and rows[0].summary == "Dockworkers walk out."


def test_entities_are_refused():
    import pytest

    with pytest.raises(ValueError):
        parse('<!DOCTYPE x [<!ENTITY a "b">]><rss><channel/></rss>', "X", NOW)


def test_get_merges_feeds_caches_and_survives_a_failed_feed():
    calls = []

    async def fetch(url: str) -> str:
        calls.append(url)
        if "bbci" in url:
            raise RuntimeError("down")
        return RSS

    feed = GeneralNews(lambda: NOW, fetch)
    rows = asyncio.run(feed.get("world"))
    assert [h.title for h in rows] == ["Port strike widens"]
    asyncio.run(feed.get("world"))
    assert len(calls) == 2  # second read came from the cache
    assert asyncio.run(feed.get("sports")) == []


def test_html_entities_in_headlines_and_summaries_are_decoded():
    from datetime import datetime, timezone
    from mytrader.engine.general_news import parse
    now = datetime(2026, 11, 10, 20, tzinfo=timezone.utc)
    xml = ('<rss><channel><item><title>Fear &amp;amp; Greed</title><link>https://x.test/a</link>'
           '<pubDate>Tue, 10 Nov 2026 19:00:00 GMT</pubDate><description>S&amp;amp;P up</description></item></channel></rss>')
    h = parse(xml, "T", now)[0]
    assert h.title == "Fear & Greed"
    assert "S&P" in h.summary


def test_story_pictures_come_from_media_tags_and_must_be_https():
    from datetime import datetime, timezone

    from mytrader.engine.general_news import parse
    from mytrader.engine.news import _alpaca_image

    xml = """<rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
    <item><title>With picture</title><link>https://x.test/a</link><pubDate>Fri, 13 Nov 2026 10:00:00 GMT</pubDate>
      <media:thumbnail url="https://img.test/a.jpg"/></item>
    <item><title>Insecure picture</title><link>https://x.test/b</link><pubDate>Fri, 13 Nov 2026 10:00:00 GMT</pubDate>
      <media:content url="http://img.test/b.jpg" medium="image"/></item>
    <item><title>Plain</title><link>https://x.test/c</link><pubDate>Fri, 13 Nov 2026 10:00:00 GMT</pubDate></item>
    </channel></rss>"""
    out = parse(xml, "Test", datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc))
    assert [h.image for h in out] == ["https://img.test/a.jpg", "", ""]
    ims = [{"size": "large", "url": "https://i.test/l.jpg"}, {"size": "small", "url": "https://i.test/s.jpg"}]
    assert _alpaca_image(ims) == "https://i.test/s.jpg"
    assert _alpaca_image([{"size": "small", "url": "http://i.test/s.jpg"}]) == ""


def test_stock_news_is_read_every_two_minutes_while_the_market_is_open_and_every_twenty_when_shut():
    from datetime import timedelta

    from mytrader.engine.news import CACHE_CLOSED, CACHE_OPEN, cache_for

    open_ = datetime(2026, 11, 16, 15, 0, tzinfo=timezone.utc)  # 10:00 New York, a Monday session
    shut = datetime(2026, 11, 14, 15, 0, tzinfo=timezone.utc)  # a Saturday
    assert cache_for(open_) == CACHE_OPEN == timedelta(minutes=2)
    assert cache_for(shut) == CACHE_CLOSED == timedelta(minutes=20)


def test_the_world_us_and_business_feeds_are_read_at_most_every_five_minutes():
    from datetime import timedelta

    from mytrader.engine.general_news import CACHE_FOR

    assert CACHE_FOR == timedelta(minutes=5)
