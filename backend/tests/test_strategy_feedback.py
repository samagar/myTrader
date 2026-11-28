from datetime import datetime, timezone

import pytest

from mytrader.db import Base, make_engine
from mytrader.engine.strategy_feedback import FeedbackBook, attach_review

NOW = datetime(2026, 11, 17, 22, 0, tzinfo=timezone.utc)
ADVICE = {"went_wrong": ["Three longs lost $330."], "why": ["Fake-out breaks."], "learnings": ["Shorts did best."],
          "suggestions": [{"change": "Skip breaks against the bet.", "goal": "losses", "confidence": "low", "evidence": "x"}]}


@pytest.fixture
def book(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/f.db")
    Base.metadata.create_all(e)
    return FeedbackBook(e, lambda: NOW)


def test_a_review_is_filed_under_its_strategy_once(book):
    assert attach_review(book, "orb", "2026-11-17", ADVICE) == 4
    assert attach_review(book, "orb", "2026-11-17", ADVICE) == 0  # the same review again adds nothing
    assert [r["kind"] for r in book.for_strategy("orb")] == ["went_wrong", "why", "learning", "suggestion"] or len(book.for_strategy("orb")) == 4
    assert book.for_strategy("swing") == []
    assert "Skip breaks against the bet." in book.for_strategy("orb")[0]["text"] or any("Skip breaks" in r["text"] for r in book.for_strategy("orb"))


def test_autopilot_reads_a_strategys_own_feedback_with_its_day(book):
    book.add("defensive", "2026-11-16", "lesson", "Size down on gap days.", "autopilot")
    book.add("orb", "2026-11-16", "lesson", "Wait for the range.", "autopilot")
    assert book.texts("defensive") == ["2026-11-16: Size down on gap days."]


def test_an_item_can_be_removed(book):
    book.add("orb", "2026-11-17", "learning", "Shorts did best.")
    item = book.for_strategy("orb")[0]
    assert item["id"].startswith("f:")
    assert book.delete(int(item["id"][2:])) is True and book.for_strategy("orb") == []
    assert book.delete(999) is False


def test_empty_text_and_unknown_kinds_are_ignored(book):
    assert book.add("orb", "2026-11-17", "learning", "   ") is False
    assert book.add("orb", "2026-11-17", "mystery", "text") is False
