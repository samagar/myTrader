"""Sonnet's second opinion on a signal. It never creates a signal, and a signal stands without it.

The prompt carries market facts only: never account numbers, equity, position size or holdings."""
import json
import logging
import time
from dataclasses import dataclass
from typing import Literal

import anthropic
from pydantic import BaseModel

from mytrader.ai.ledger import AiLedger
from mytrader.config import Settings
from mytrader.engine.signals import Signal, SignalStore

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-5-5"
FEATURE = "signal_opinion"
MAX_TOKENS = 2000
SYSTEM = (
    "You review a rule-based trade idea as a sceptical second opinion. Say whether the facts "
    "support it. Use agree, caution or disagree, and give a reason in at most two short "
    "sentences. Judge only the facts given. This is decision support, not financial advice."
)


class _Verdict(BaseModel):
    verdict: Literal["agree", "caution", "disagree"]
    reasoning: str


@dataclass(frozen=True)
class Opinion:
    verdict: str
    reasoning: str


def _prompt(signal: Signal, context: dict) -> str:
    return json.dumps({
        "symbol": signal.symbol,
        "setup": signal.setup,
        "style": signal.style,
        "side": signal.side,
        "entry_zone": [str(signal.entry_low), str(signal.entry_high)],
        "stop": str(signal.stop),
        "target": str(signal.target),
        "reward_to_risk": str(signal.reward_risk),
        "score": signal.score,
        "checklist": signal.checklist,
        "market": {k: str(v) for k, v in context.items()},
    })


class SecondOpinion:
    def __init__(self, client, ledger: AiLedger, store: SignalStore, settings: Settings) -> None:
        self._client, self._ledger, self._store = client, ledger, store
        self._cap = settings.signals.opinion_daily_cap

    async def review(self, signal: Signal, context: dict, auto: bool = True) -> Opinion | None:
        if self._client is None or self._ledger.can_spend() == "paused":
            return None
        if auto and self._store.opinions_today() >= self._cap:
            return None
        started = time.monotonic()
        try:
            response = await self._client.messages.parse(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=SYSTEM,
                messages=[{"role": "user", "content": _prompt(signal, context)}],
                output_format=_Verdict,
            )
        except anthropic.APIError as exc:
            log.warning("Second opinion failed: %s", type(exc).__name__)
            return None
        usage = response.usage
        self._ledger.record(FEATURE, MODEL, usage.input_tokens, usage.output_tokens,
                            int((time.monotonic() - started) * 1000))
        parsed = response.parsed_output
        if response.stop_reason == "refusal" or parsed is None:
            return None
        self._store.set_opinion(signal.id, parsed.verdict, parsed.reasoning)
        return Opinion(parsed.verdict, parsed.reasoning)
