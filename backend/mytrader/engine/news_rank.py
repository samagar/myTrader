"""The biggest stories of the day: a plain ranking of headlines, no AI.

A story matters more when several outlets cover it, so the main signal is how many other headlines share
its key words. A named catalyst (earnings, upgrade, lawsuit and so on), a stock tied to it and a clear
bullish or bearish lean add a little, and a fresher story edges out an older one. Near-duplicates are
dropped so the five are five different stories."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

SHARED = 3  # significant words two headlines must share to count as the same story
DUPLICATE = 3  # a candidate sharing this many words with one already chosen is the same story
STOP = frozenset(
    "about after again also amid back been before being between could from have into just more most over says said "
    "than that their them then there these they this those through under until very were what when where which while "
    "will with would your year years week today news live update updates report reports".split()
)


def words(title: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z0-9']+", title.lower()) if len(w) >= 4 and w not in STOP)


def score(item, others_words: list[frozenset[str]], now: datetime) -> float:
    mine = words(item.title)
    coverage = sum(1 for o in others_words if len(mine & o) >= SHARED)
    age = now - item.ts
    fresh = 2 if age < timedelta(hours=3) else 1 if age < timedelta(hours=12) else 0
    return (3 * min(coverage, 4) + (3 if item.catalyst else 0) + (1 if item.symbols else 0)
            + (1 if item.lean != "neutral" else 0) + fresh)


def top_stories(items: list, n: int, now: datetime, within: timedelta = timedelta(hours=24), avoid: list | None = None) -> list:
    """The `n` biggest different stories from the last `within`, best first. Stories like any in `avoid`
    (already shown under another tag) are skipped, so the same story is not listed twice."""
    recent = [h for h in items if now - h.ts <= within and h.ts <= now + timedelta(minutes=5)]
    sets = [words(h.title) for h in recent]
    ranked = sorted(
        ((score(h, [s for j, s in enumerate(sets) if j != i], now), h) for i, h in enumerate(recent)),
        key=lambda p: (-p[0], -p[1].ts.timestamp()),
    )
    chosen: list = []
    taken = list(avoid or [])
    for _, h in ranked:
        w = words(h.title)
        if any(len(w & words(c.title)) >= DUPLICATE for c in [*taken, *chosen]):
            continue
        chosen.append(h)
        if len(chosen) == n:
            break
    return chosen
