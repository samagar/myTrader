"""Scripted market data for demo mode: no keys, no network, and prices that move."""
import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta
from decimal import Decimal

from mytrader.models import AccountSnapshot, Bar, Position, Quote

STEP_SECONDS = 5  # the script moves on one step this often
BPS = Decimal(10_000)
CENT = Decimal("0.01")
BASES = {
    "SPY": "690", "QQQ": "620", "AAPL": "190", "MSFT": "420", "NVDA": "130",
    "XLK": "240", "XLF": "52", "XLV": "150", "XLE": "90", "XLI": "140", "XLY": "210",
    "XLP": "80", "XLU": "82", "XLB": "92", "XLRE": "42", "XLC": "105",
}
WIGGLE_BPS = (0, 3, 6, 9, 7, 4, 1, -2, -1, 2, 5, 8, 10, 6, 2, -3)
DAY_MOVE_BPS = (60, 70, 80, 90, 75)


def demo_accounts(as_of: datetime) -> list[AccountSnapshot]:
    return [AccountSnapshot("DEMO", Decimal("60000"), Decimal("12000"), as_of)]


def demo_positions() -> list[Position]:
    return [
        Position("DEMO", "AAPL", Decimal("40"), Decimal("182.50"), None),
        Position("DEMO", "MSFT", Decimal("20"), Decimal("405.00"), None),
        Position("DEMO", "NVDA", Decimal("60"), Decimal("121.40"), None),
    ]


class DemoMarket:
    """Quotes, bars and VIX in one place. A gentle rise over the 20 and 50-day averages reads
    as a trend up; every symbol follows a fixed wiggle around its day move."""

    def __init__(self, clock: Callable[[], datetime], tick_seconds: float = 1.0) -> None:
        self._clock = clock
        self._start = clock()
        self._tick_seconds = tick_seconds

    def _quote(self, symbol: str) -> Quote:
        now = self._clock()
        step = int((now - self._start).total_seconds() // STEP_SECONDS)
        seed = sum(map(ord, symbol))
        move = DAY_MOVE_BPS[seed % len(DAY_MOVE_BPS)] + WIGGLE_BPS[(step + seed) % len(WIGGLE_BPS)]
        base = Decimal(BASES[symbol])
        return Quote(symbol, (base * (1 + move / BPS)).quantize(CENT), base, now)

    async def get_quotes(self, symbols: list[str]) -> dict[str, Quote]:
        return {s: self._quote(s) for s in symbols if s in BASES}

    async def stream_quotes(self, symbols: list[str]) -> AsyncIterator[Quote]:
        while True:
            for symbol in symbols:
                if symbol in BASES:
                    yield self._quote(symbol)
            await asyncio.sleep(self._tick_seconds)

    async def get_bars(
        self, symbols: list[str], timeframe: str, start: datetime, end: datetime
    ) -> dict[str, list[Bar]]:
        return {s: self._bars(s, timeframe, end) for s in symbols if s in BASES}

    def _bars(self, symbol: str, timeframe: str, end: datetime) -> list[Bar]:
        base = Decimal(BASES[symbol])
        if timeframe == "1Min":
            close = base * Decimal("1.002")
            return [
                Bar(symbol, end - timedelta(minutes=i), close, close, close, close, 1000)
                for i in range(5, 0, -1)
            ]
        bars = []
        for days_ago in range(60, 0, -1):
            close = base * (1 - Decimal(days_ago) / 1000)
            ts = end - timedelta(days=days_ago)
            bars.append(Bar(symbol, ts, close, close, close, close, 1_000_000))
        return bars

    async def get_vix(self) -> tuple[Decimal, Decimal]:
        return Decimal("15.8"), Decimal("-0.4")
