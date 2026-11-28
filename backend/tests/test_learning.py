from datetime import datetime, timezone

from mytrader.db import Base, make_engine
from mytrader.engine.learning import LearningLog

now = {"t": datetime(2026, 11, 9, 15, 0, tzinfo=timezone.utc)}


def test_saves_one_learning_a_day_and_lists_newest_first(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    log = LearningLog(e, lambda: now["t"])
    log.save_today("rsi", "AAPL", "RSI 72")
    again = log.save_today("macd", "MSFT", "other")
    assert again["lesson_id"] == "rsi" and again["example"] == "RSI 72"
    now["t"] = datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)
    log.save_today("ma", None, "")
    assert [h["lesson_id"] for h in log.history()] == ["ma", "rsi"]
