from datetime import datetime, timedelta, timezone

from mytrader.db import Base, make_engine
from mytrader.engine.news import Headline
from mytrader.engine.news_store import NewsStore

NOW = datetime.now(timezone.utc)


def h(i, title, days_ago=1, symbols=("AAA",)):
    return Headline(str(i), list(symbols), title, "src", f"http://x/{i}", NOW - timedelta(days=days_ago), "Upgrade", "bullish", "sum")


def store(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    return NewsStore(e)


def test_saves_once_searches_by_text_and_symbol(tmp_path):
    s = store(tmp_path)
    rows = [h(1, "AAA upgrade at big bank"), h(2, "BBB lawsuit", symbols=("BBB",))]
    s.save(rows, NOW)
    s.save(rows, NOW)
    assert len(s.search()) == 2
    assert [r["id"] for r in s.search("lawsuit")] == ["2"]
    assert [r["id"] for r in s.search(symbol="AAA")] == ["1"]
    assert s.search(symbol="AA") == []


def test_old_headlines_are_not_kept(tmp_path):
    s = store(tmp_path)
    s.save([h(1, "old", days_ago=100), h(2, "new", days_ago=2)], NOW)
    assert [r["id"] for r in s.search()] == ["2"]
