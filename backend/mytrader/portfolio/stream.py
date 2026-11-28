"""The live quote stream and the throttle on what it broadcasts. Both run on the event loop."""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Literal

from mytrader.models import Quote
from mytrader.providers.alpaca import FatalProviderError, pick_stream_symbols
from mytrader.providers.base import QuoteProvider
from mytrader.providers.status import StatusRegistry

log = logging.getLogger(__name__)
ALWAYS_STREAMED = ["SPY", "QQQ"]


class QuoteStream:
    """Streams what fits under the symbol cap; the rest refresh in the sync.

    A rejected key or plan ends streaming until the app restarts, and polling carries on. Any
    other failure leaves the stream stopped for the next ensure() to start again.
    """

    def __init__(
        self, provider: QuoteProvider, on_quote: Callable[[Quote], None], status: StatusRegistry
    ) -> None:
        self._provider = provider
        self._on_quote = on_quote
        self._status = status
        self._task: asyncio.Task | None = None
        self._symbols: set[str] = set()
        self.detail: str | None = None
        self._fatal = False

    @property
    def state(self) -> Literal["running", "stopped", "failed"]:
        if self._fatal:
            return "failed"
        return "running" if self._task is not None and not self._task.done() else "stopped"

    async def ensure(self, held: list[str]) -> None:
        """Start the stream, or restart it if the symbols to stream have changed."""
        if self._fatal:
            return
        streamed, _ = pick_stream_symbols(held, ALWAYS_STREAMED)
        if self.state == "running" and set(streamed) == self._symbols:
            return
        await self.stop()
        self._symbols = set(streamed)
        self._task = asyncio.create_task(self._run(streamed))

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def _run(self, symbols: list[str]) -> None:
        try:
            async for quote in self._provider.stream_quotes(symbols):
                try:
                    self._on_quote(quote)
                except Exception as exc:  # noqa: BLE001 - one bad tick must not end the stream
                    log.error("Could not apply a tick: %s", type(exc).__name__)
        except FatalProviderError as exc:
            log.error("Quote stream stopped for good: %s", exc)
            self._status.failed("alpaca", exc)
            self._fatal, self.detail = True, str(exc)
        except Exception as exc:  # noqa: BLE001 - includes anything the provider did not wrap
            log.warning("Quote stream ended: %s", type(exc).__name__)
            self._status.failed("alpaca", exc)
            self.detail = type(exc).__name__


class Throttle:
    """Runs flush at most once per interval, and always after the last trigger."""

    def __init__(self, interval: float, flush: Callable[[], Awaitable[None]]) -> None:
        self.interval = interval
        self._flush = flush
        self._last = float("-inf")
        self._handle: asyncio.TimerHandle | None = None
        self._task: asyncio.Task | None = None

    def trigger(self) -> None:
        if self._handle is None:
            loop = asyncio.get_running_loop()
            delay = max(0.0, self._last + self.interval - loop.time())
            self._handle = loop.call_later(delay, self._fire)

    def cancel(self) -> None:
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None

    def _fire(self) -> None:
        self._handle = None
        self._last = asyncio.get_running_loop().time()
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            await self._flush()
        except Exception as exc:  # noqa: BLE001 - the next tick tries again
            log.error("Could not broadcast a tick: %s", type(exc).__name__)
