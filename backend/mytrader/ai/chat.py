"""Chat with Sonnet about one stock. The facts (indicators, news, trade plan) are rebuilt on the
server for each question; the browser only sends the conversation. Market facts only: never
account numbers, equity, position size or holdings."""
import json
import logging
import time

import anthropic

from mytrader.ai.ledger import AiLedger

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-5"
FEATURE = "chat"
MAX_TOKENS = 1200
MAX_TURNS = 12
SYSTEM = (
    "You are a sceptical trading assistant inside the user's personal trading dashboard. The user "
    "asks follow-up questions about one stock. Answer from the FACTS below plus general market "
    "knowledge, and say when something is not in the facts. Be concise (under 150 words unless asked "
    "for more), plain and specific; point out risks and what would prove the idea wrong. The dashboard "
    "never places orders and you cannot either. This is decision support, not financial advice.\n\nFACTS:\n"
)


class Chat:
    def __init__(self, client, ledger: AiLedger) -> None:
        self._client, self._ledger = client, ledger

    def available(self) -> str | None:
        """Why chat cannot run right now, or None when it can."""
        if self._client is None:
            return "Add an Anthropic key in Settings to chat with Sonnet."
        if self._ledger.can_spend() == "paused":
            return "The AI budget is used up for this month. Raise it in Settings."
        return None

    async def reply(self, facts: dict, history: list[dict]) -> str | None:
        """Sonnet's answer to the last user message, or None when the call fails."""
        if self.available():
            return None
        turns = [{"role": m["role"], "content": m["content"]} for m in history[-MAX_TURNS:]]
        while turns and turns[0]["role"] != "user":
            turns.pop(0)
        if not turns or turns[-1]["role"] != "user":
            return None
        started = time.monotonic()
        try:
            response = await self._client.messages.create(
                model=MODEL, max_tokens=MAX_TOKENS,
                system=SYSTEM + json.dumps(facts, default=str), messages=turns,
            )
        except anthropic.APIError as exc:
            log.warning("Chat failed: %s", type(exc).__name__)
            return None
        usage = response.usage
        self._ledger.record(FEATURE, MODEL, usage.input_tokens, usage.output_tokens,
                            int((time.monotonic() - started) * 1000))
        if response.stop_reason == "refusal":
            return None
        text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
        return text or None
