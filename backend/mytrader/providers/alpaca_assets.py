"""Alpaca's list of active US equities: one read-only GET, no trading client.

Keys go only in request headers. Errors carry a status code and never any key text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import httpx

from mytrader.providers.alpaca import FatalProviderError
from mytrader.providers.base import ProviderError

# Alpaca serves /v2/assets on both hosts. Live keys work on the first, paper keys on the second.
LIVE_URL = "https://api.alpaca.markets"
PAPER_URL = "https://paper-api.alpaca.markets"
_SYMBOL = re.compile(r"^[A-Z0-9.\-]+$")


@dataclass(frozen=True)
class Asset:
    symbol: str
    shortable: bool
    easy_to_borrow: bool


class AlpacaAssets:
    def __init__(
        self, key: str, secret: str, *, base_url: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._key, self._secret = key, secret
        self._hosts = [base_url.rstrip("/")] if base_url else [LIVE_URL, PAPER_URL]
        self._client = client

    def __repr__(self) -> str:  # never expose keys
        return f"AlpacaAssets(hosts={self._hosts!r})"

    async def list_tradable(self) -> list[Asset]:
        """Keys belong to one host, and nothing in them says which, so try each in turn."""
        for host in self._hosts[:-1]:
            try:
                return await self._list(host)
            except FatalProviderError:
                continue
        return await self._list(self._hosts[-1])

    async def _list(self, host: str) -> list[Asset]:
        headers = {"APCA-API-KEY-ID": self._key, "APCA-API-SECRET-KEY": self._secret}
        params = {"status": "active", "asset_class": "us_equity"}
        url = f"{host}/v2/assets"
        try:
            if self._client is not None:
                resp = await self._client.get(url, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=30) as client:
                    resp = await client.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Alpaca assets request failed ({type(exc).__name__}).") from None
        status = resp.status_code
        if status in (401, 403):
            raise FatalProviderError(
                f"Alpaca rejected the API keys (HTTP {status}). Check ALPACA_API_KEY and "
                "ALPACA_API_SECRET in .env."
            )
        if status != 200:
            raise ProviderError(f"Alpaca assets request failed (HTTP {status}).")
        try:
            rows = resp.json()
            return [
                Asset(r["symbol"], bool(r.get("shortable")), bool(r.get("easy_to_borrow")))
                for r in rows
                if r.get("tradable") and _SYMBOL.match(r.get("symbol") or "")
            ]
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError("Alpaca assets response was not understood.") from None
