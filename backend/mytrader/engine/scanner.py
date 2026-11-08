"""The funnel from the universe to the names worth watching today."""
import logging
from collections.abc import Awaitable, Callable
from decimal import Decimal

from mytrader.engine.universe import UniverseMember
from mytrader.providers.base import ProviderError

log = logging.getLogger(__name__)

GAP_PCT = Decimal("3")
IN_PLAY_MIN = 50
IN_PLAY_MAX = 100
CHUNK = 200


class Scanner:
    def __init__(
        self,
        members: Callable[[], list[UniverseMember]],
        quotes,
        holdings: Callable[[], list[str]],
        get_movers: Callable[[], Awaitable[list[str]]],
        watchlist: Callable[[], list[str]] = lambda: [],
    ) -> None:
        self._members, self._quotes, self._holdings = members, quotes, holdings
        self._get_movers = get_movers
        self._watchlist = watchlist
        self._gappers: list[str] = []
        self._movers: list[str] = []
        self._watch: list[str] = []

    async def _quotes_for(self, symbols: list[str]) -> dict:
        """Quotes for as many symbols as possible: a refused batch is retried one at a time."""
        try:
            return await self._quotes.get_quotes(symbols)
        except ProviderError:
            if len(symbols) == 1:
                log.warning("No quote for %s", symbols[0])
                return {}
        out: dict = {}
        for symbol in symbols:
            out.update(await self._quotes_for([symbol]))
        return out

    async def premarket(self) -> list[str]:
        """Symbols gapping 3% or more either way, biggest gap first."""
        symbols = [m.symbol for m in self._members()]
        gaps: dict[str, Decimal] = {}
        for i in range(0, len(symbols), CHUNK):
            for symbol, q in (await self._quotes_for(symbols[i: i + CHUNK])).items():
                if q.prior_close:
                    gap = abs(q.price / q.prior_close - 1) * 100
                    if gap >= GAP_PCT:
                        gaps[symbol] = gap
        self._gappers = sorted(gaps, key=lambda s: (-gaps[s], s))
        return self._gappers

    async def movers(self) -> list[str]:
        try:
            members = {m.symbol for m in self._members()}
            self._movers = [s for s in await self._get_movers() if s in members]
        except ProviderError as exc:
            log.warning("Movers unavailable: %s", type(exc).__name__)
        return self._movers

    def eligible(self, symbol: str) -> bool:
        """Only universe names can signal: they passed the price and liquidity filter."""
        return any(m.symbol == symbol for m in self._members())

    def watch(self, symbols: list[str]) -> None:
        """Tomorrow's names from the nightly scan."""
        self._watch = list(symbols)

    @property
    def in_play(self) -> list[str]:
        """Holdings, then up to 100 names; the most liquid fill it to 50 on a quiet morning."""
        holdings = list(dict.fromkeys(self._holdings()))
        names = list(dict.fromkeys([*self._watchlist(), *self._gappers, *self._movers, *self._watch]))
        names = [n for n in names if n not in holdings][:IN_PLAY_MAX]
        if len(names) < IN_PLAY_MIN:
            liquid = sorted(self._members(), key=lambda m: m.avg_dollar_volume, reverse=True)
            for member in liquid:
                if len(names) >= IN_PLAY_MIN:
                    break
                if member.symbol not in names and member.symbol not in holdings:
                    names.append(member.symbol)
        return [*holdings, *names]

    def live_set(self, limit: int = 25) -> list[str]:
        holdings = set(self._holdings())
        return [s for s in self.in_play if s not in holdings][:limit]
