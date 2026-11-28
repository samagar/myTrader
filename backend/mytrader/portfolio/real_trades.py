"""Your closed Robinhood trades, read from its trade history and kept for a few minutes."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from mytrader.models import ClosedTrade
from mytrader.portfolio.accounts import mask

log = logging.getLogger(__name__)
TTL_SECONDS = 300


def to_row(t: ClosedTrade) -> dict:
    """One closed trade as the page shows it. A sale closes a long and a buy covers a short, so the
    entry price is worked back from the exit and the gain."""
    long = t.side == "sell"
    per_share = t.realized / t.qty if t.qty else Decimal(0)
    entry = (t.price - per_share) if long else (t.price + per_share)
    cost = entry * t.qty
    return {
        "id": f"{mask(t.account_id)}:{t.symbol}:{t.ts.isoformat()}:{t.qty}",
        "account": mask(t.account_id),  # the same masked id the Accounts list uses
        "symbol": t.symbol,
        "side": "long" if long else "short",
        "qty": t.qty,
        "entry": entry.quantize(Decimal("0.01")),
        "exit": t.price,
        "pnl": t.realized,
        "pnl_pct": (t.realized / cost * 100).quantize(Decimal("0.01")) if cost else None,
        "closed_at": t.ts,
    }


class RealTrades:
    def __init__(self, fetch: Callable | None, clock: Callable[[], datetime]) -> None:
        self._fetch, self._clock = fetch, clock
        self._rows: list[dict] = []
        self._at: datetime | None = None
        self.error: str | None = None

    @property
    def available(self) -> bool:
        return self._fetch is not None

    async def trades(self) -> list[dict]:
        """Newest first. A failed read keeps the last good list and says so in `error`."""
        if self._fetch is None:
            return []
        now = self._clock()
        if self._at is None or (now - self._at).total_seconds() > TTL_SECONDS:
            try:
                self._rows = [to_row(t) for t in await self._fetch("3month")]
                self.error = None
            except Exception as exc:  # the page shows a note; one failed read is not fatal
                log.warning("Robinhood trade history read failed: %s", type(exc).__name__)
                self.error = "Couldn't read your Robinhood trade history just now."
            self._at = now
        return self._rows
