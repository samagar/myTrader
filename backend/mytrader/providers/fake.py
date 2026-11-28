"""In-memory providers for tests and demo mode."""
import asyncio
from collections.abc import AsyncIterator
from datetime import date, datetime, timezone
from decimal import Decimal

from mytrader.models import AccountSnapshot, Position, Quote


class FakePortfolioProvider:
    def __init__(
        self,
        accounts: list[AccountSnapshot] | None = None,
        positions: list[Position] | None = None,
        realized: dict[date, Decimal] | None = None,
    ) -> None:
        self.accounts = list(accounts or [])
        self.positions = list(positions or [])
        self.realized = dict(realized or {})
        self._error: Exception | None = None
        self._realized_error: Exception | None = None
        self._realized_error_day: date | None = None
        self.realized_days: list[date] = []
        self.sync_calls = 0  # every sync starts with get_accounts

    def fail_with(self, exc: Exception | None) -> None:
        """Make every call raise exc; pass None to recover."""
        self._error = exc

    def fail_realized_with(self, exc: Exception | None, day: date | None = None) -> None:
        """Make only get_realized_pnl raise exc, for one day if given; pass None to recover."""
        self._realized_error = exc
        self._realized_error_day = day

    def add_cash(self, amount: Decimal) -> None:
        """Raise equity on the account snapshot(s) by amount."""
        now = datetime.now(timezone.utc)
        self.accounts = [
            AccountSnapshot(a.account_id, a.equity + amount, a.buying_power, now)
            for a in self.accounts
        ]

    def _check(self) -> None:
        if self._error is not None:
            raise self._error

    async def get_accounts(self) -> list[AccountSnapshot]:
        self.sync_calls += 1
        self._check()
        return list(self.accounts)

    async def get_positions(self) -> list[Position]:
        self._check()
        return list(self.positions)

    async def get_realized_pnl(self, day: date) -> Decimal:
        self._check()
        self.realized_days.append(day)
        if self._realized_error is not None and self._realized_error_day in (None, day):
            raise self._realized_error
        return self.realized.get(day, Decimal("0"))


class FakeQuoteProvider:
    def __init__(self, quotes: list[Quote] | None = None) -> None:
        self.quotes = {q.symbol: q for q in (quotes or [])}
        self._error: Exception | None = None

    def fail_with(self, exc: Exception | None) -> None:
        """Make every call raise exc; pass None to recover."""
        self._error = exc

    def _check(self) -> None:
        if self._error is not None:
            raise self._error

    async def get_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        self._check()
        return {s: self.quotes[s] for s in symbols if s in self.quotes}

    async def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]:
        self._check()
        for s in symbols:
            if s in self.quotes:
                yield self.quotes[s]
                await asyncio.sleep(0)
