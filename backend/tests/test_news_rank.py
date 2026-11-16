from datetime import datetime, timedelta, timezone

from mytrader.engine.news import Headline
from mytrader.engine.news_rank import top_stories, words
from tests.test_api import config_path, container, demo_client  # noqa: F401 - fixtures

NOW = datetime(2026, 11, 16, 18, 0, tzinfo=timezone.utc)


def h(i, title, hours_ago=1, catalyst=None, lean="neutral", symbols=()):
    return Headline(id=str(i), symbols=list(symbols), title=title, source=f"src{i}", url=f"https://x/{i}", ts=NOW - timedelta(hours=hours_ago),
                    catalyst=catalyst, lean=lean)


def test_a_story_covered_by_several_outlets_beats_a_lone_headline():
    items = [
        h(1, "Federal Reserve holds interest rates steady amid inflation worries", 2),
        h(2, "Fed holds interest rates steady as inflation worries linger", 3),
        h(3, "Federal Reserve keeps interest rates steady, inflation worries remain", 4),
        h(4, "Local bakery wins regional award for sourdough bread", 0.5),
    ]
    top = top_stories(items, 5, NOW)
    assert top[0].id in {"1", "2", "3"} and top[-1].id == "4"


def test_the_same_story_appears_once_and_old_headlines_are_left_out():
    items = [h(1, "Nvidia earnings beat estimates as data center sales surge", 2), h(2, "Nvidia earnings beat estimates, data center sales surge again", 2),
             h(3, "Oil prices slide on weak demand forecasts from agency", 5), h(4, "Old story about nothing much important here today", 40)]
    top = top_stories(items, 5, NOW)
    assert [t.id for t in top].count("1") + [t.id for t in top].count("2") == 1
    assert "4" not in [t.id for t in top]  # older than 24 hours


def test_a_catalyst_and_a_clear_lean_lift_a_headline_and_the_limit_is_respected():
    items = [h(1, "Quiet note about a company", 2), h(2, "Acme upgraded by analysts on strong guidance", 2, catalyst="upgrade", lean="bullish", symbols=["ACME"])]
    assert top_stories(items, 1, NOW)[0].id == "2"
    many = [h(i, f"story{i}aaaa topic{i}bbbb thing{i}cccc matter{i}dddd", 1) for i in range(10)]
    assert len(top_stories(many, 5, NOW)) == 5
    assert "bread" in words("Local bakery wins award for sourdough bread") and "for" not in words("for the")


def test_the_news_route_gives_only_the_top_stories_per_feed_when_asked(demo_client):
    c = demo_client.app.state.container
    now = c.clock()

    async def get(name):
        return [Headline(id=f"{name}{i}", symbols=[], title=f"{name}story{i}aaaa {name}topic{i}bbbb {name}thing{i}cccc {name}matter{i}dddd", source="s", url=f"https://x/{name}{i}",
                         ts=now - timedelta(minutes=i), catalyst=None, lean="neutral") for i in range(9)]

    c.general_news.get = get
    r = demo_client.get("/api/news?feeds=world,us&top=5")
    assert r.status_code == 200
    rows = r.json()
    assert [x["category"] for x in rows] == ["world"] * 5 + ["us"] * 5
    assert len(demo_client.get("/api/news?feeds=world").json()) == 9  # without top it is the plain newest-first list


def test_a_story_already_shown_under_another_tag_is_skipped_and_the_next_best_takes_its_place():
    a = [h(1, "Nvidia dismisses campaign backing former chief executive return", 1), h(2, "Quiet unrelated item about gardening supplies sales", 2)]
    b = [h(3, "Nvidia dismisses campaign as president backs former chief executive", 1), h(4, "Another separate item regarding harvest festival crowds", 2)]
    first = top_stories(a, 2, NOW)
    second = top_stories(b, 2, NOW, avoid=first)
    assert [x.id for x in first] == ["1", "2"] and [x.id for x in second] == ["4"]
