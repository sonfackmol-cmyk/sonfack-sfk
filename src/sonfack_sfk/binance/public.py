"""REST public Binance : klines, tickers, carnet, exchangeInfo. Aucune clé, aucun ordre."""

from __future__ import annotations

from typing import Any, Optional

import aiohttp

from sonfack_sfk.binance.rest import _parse_kline
from sonfack_sfk.config import PUBLIC_REST_BASES, assert_public_market_url
from sonfack_sfk.models import Candle


class PublicRest:
    def __init__(self) -> None:
        self.base = PUBLIC_REST_BASES[0]
        self._session: Optional[aiohttp.ClientSession] = None

    async def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=12)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _get(self, path: str, params: Optional[dict[str, Any]] = None) -> Any:
        last_error: Exception | None = None
        bases = (self.base,) + tuple(b for b in PUBLIC_REST_BASES if b != self.base)
        session = await self.session()
        for base in bases:
            url = f"{base}{path}"
            assert_public_market_url(url)
            try:
                async with session.get(url, params=params) as resp:
                    data = await resp.json(content_type=None)
                    if resp.status >= 400:
                        raise RuntimeError(f"REST public {path} HTTP {resp.status}: {data}")
                    self.base = base
                    return data
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                continue
        raise RuntimeError(f"Données publiques Binance injoignables: {last_error}")

    async def ping(self) -> bool:
        await self._get("/v3/ping")
        return True

    async def exchange_info(self) -> dict[str, Any]:
        return await self._get("/v3/exchangeInfo")

    async def klines(self, symbol: str, interval: str, limit: int = 200) -> list[Candle]:
        raw = await self._get("/v3/klines", {"symbol": symbol, "interval": interval, "limit": limit})
        return [_parse_kline(row) for row in raw]

    async def depth(self, symbol: str, limit: int = 50) -> dict[str, Any]:
        return await self._get("/v3/depth", {"symbol": symbol, "limit": limit})

    async def book_ticker(self, symbol: str) -> dict[str, Any]:
        return await self._get("/v3/ticker/bookTicker", {"symbol": symbol})

    async def ticker_24h(self, symbol: str) -> dict[str, Any]:
        return await self._get("/v3/ticker/24hr", {"symbol": symbol})

    async def price(self, symbol: str) -> float:
        data = await self._get("/v3/ticker/price", {"symbol": symbol})
        return float(data["price"])
