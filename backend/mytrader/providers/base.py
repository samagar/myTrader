from collections.abc import AsyncIterator
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from mytrader.models import AccountSnapshot, Bar, Position, Quote


class ProviderError(Exception):
    """A data source failed."""


class AuthExpired(ProviderError):
    """Credentials/session expired; user must re-authenticate."""


class PortfolioProvider(Protocol):
    async def get_accounts(self) -> list[AccountSnapshot]: ...

    async def get_positions(self) -> list[Position]: ...

    async def get_realized_pnl(self, day: date) -> Decimal: ...


class QuoteProvider(Protocol):
    async def get_quotes(self, symbols: list[str]) -> dict[str, Quote]: ...

    def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]: ...


class BarProvider(Protocol):
    async def get_bars(
        self, symbols: list[str], timeframe: str, start: datetime, end: datetime
    ) -> dict[str, list[Bar]]: ...
