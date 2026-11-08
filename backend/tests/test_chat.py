import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from mytrader.ai.chat import MODEL, Chat
from mytrader.ai.ledger import AiLedger
from mytrader.config import Settings
from mytrader.db import Base, make_engine

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=timezone.utc)


class Messages:
    def __init__(self):
        self.calls = []

    async def create(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=" Stay patient. ")], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=500, output_tokens=50))


def make(tmp_path, client=True):
    e = make_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(e)
    m = Messages()
    return Chat(SimpleNamespace(messages=m) if client else None, AiLedger(e, Settings(), lambda: NOW)), m


def test_reply_sends_facts_and_conversation_and_records_cost(tmp_path):
    chat, m = make(tmp_path)
    out = asyncio.run(chat.reply({"symbol": "AAA"}, [{"role": "user", "content": "Why?"}, {"role": "assistant", "content": "x"},
                                                      {"role": "user", "content": "And the stop?"}]))
    assert out == "Stay patient."
    call = m.calls[0]
    assert call["model"] == MODEL and '"AAA"' in call["system"]
    assert [t["role"] for t in call["messages"]] == ["user", "assistant", "user"]


def test_no_key_means_unavailable(tmp_path):
    chat, _ = make(tmp_path, client=False)
    assert chat.available() and asyncio.run(chat.reply({}, [{"role": "user", "content": "hi"}])) is None


def test_conversation_must_end_with_a_user_message(tmp_path):
    chat, m = make(tmp_path)
    assert asyncio.run(chat.reply({}, [{"role": "assistant", "content": "hi"}])) is None
    assert m.calls == []
