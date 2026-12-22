"""REST Binance Spot DEMO. Aucun endpoint de production."""

from __future__ import annotations

import time
from typing import Any, Optional

import aiohttp

from sonfack_sfk.binance.auth import signed_query
from sonfack_sfk.candles import normalize_epoch_ms, rest_kline_closed
from sonfack_sfk.config import DEMO_REST_API, assert_demo_only, binance_credentials
from sonfack_sfk.models import Candle


class DemoRest:
    def __init__(self) -> None:
        assert_demo_only()
        self.base = DEMO_REST_API
        self.key, self.secret = binance_credentials()
        self._session: Optional[aiohttp.ClientSession] = None

    async def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=12)
            self._session = aiohttp.ClientSession(timeout=timeout)
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def _get(self, path: str, params: Optional[dict[str, Any]] = None, signed: bool = False) -> Any:
        assert_demo_only()
        params = dict(params or {})
        headers = {}
        url = f"{self.base}{path}"
        if signed:
            if not self.key or not self.secret:
                raise RuntimeError("Clés API démo manquantes")
            params["timestamp"] = int(time.time() * 1000)
            params["recvWindow"] = 5000
            url = f"{url}?{signed_query(params, self.secret)}"
            headers["X-MBX-APIKEY"] = self.key
            params = None
        session = await self.session()
        async with session.get(url, params=params, headers=headers) as resp:
            data = await resp.json(content_type=None)
            if resp.status >= 400:
                raise RuntimeError(f"REST {path} HTTP {resp.status}: {data}")
            return data

    async def _post(self, path: str, params: dict[str, Any]) -> Any:
        assert_demo_only()
        if not self.key or not self.secret:
            raise RuntimeError("Clés API démo manquantes")
        params = dict(params)
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = 5000
        url = f"{self.base}{path}?{signed_query(params, self.secret)}"
        headers = {"X-MBX-APIKEY": self.key}
        session = await self.session()
        async with session.post(url, headers=headers) as resp:
            data = await resp.json(content_type=None)
            if resp.status >= 400:
                raise RuntimeError(f"REST POST {path} HTTP {resp.status}: {data}")
            return data

    async def _delete(self, path: str, params: dict[str, Any]) -> Any:
        assert_demo_only()
        if not self.key or not self.secret:
            raise RuntimeError("Clés API démo manquantes")
        params = dict(params)
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = 5000
        url = f"{self.base}{path}?{signed_query(params, self.secret)}"
        headers = {"X-MBX-APIKEY": self.key}
        session = await self.session()
        async with session.delete(url, headers=headers) as resp:
            data = await resp.json(content_type=None)
            if resp.status >= 400:
                raise RuntimeError(f"REST DELETE {path} HTTP {resp.status}: {data}")
            return data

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

    async def account(self) -> dict[str, Any]:
        return await self._get("/v3/account", signed=True)

    async def open_orders(self, symbol: Optional[str] = None) -> list[dict[str, Any]]:
        params = {"symbol": symbol} if symbol else {}
        return await self._get("/v3/openOrders", params, signed=True)

    async def my_trades(self, symbol: str, limit: int = 20) -> list[dict[str, Any]]:
        return await self._get("/v3/myTrades", {"symbol": symbol, "limit": limit}, signed=True)

    async def api_restrictions(self) -> dict[str, Any]:
        # Endpoint compte : vérifie l'absence de droit de retrait.
        return await self._get("/v3/account", signed=True)

    async def create_listen_key(self) -> str:
        assert_demo_only()
        if not self.key:
            raise RuntimeError("Clé API démo manquante")
        session = await self.session()
        headers = {"X-MBX-APIKEY": self.key}
        async with session.post(f"{self.base}/v3/userDataStream", headers=headers) as resp:
            data = await resp.json(content_type=None)
            if resp.status >= 400:
                raise RuntimeError(f"listenKey HTTP {resp.status}: {data}")
            return str(data["listenKey"])

    async def keepalive_listen_key(self, listen_key: str) -> None:
        session = await self.session()
        headers = {"X-MBX-APIKEY": self.key}
        async with session.put(
            f"{self.base}/v3/userDataStream",
            params={"listenKey": listen_key},
            headers=headers,
        ) as resp:
            if resp.status >= 400:
                data = await resp.json(content_type=None)
                raise RuntimeError(f"keepalive listenKey HTTP {resp.status}: {data}")


def _parse_kline(row: list[Any], at_ms: Optional[int] = None) -> Candle:
    open_time = normalize_epoch_ms(int(row[0]))
    close_time = normalize_epoch_ms(int(row[6]))
    return Candle(
        open_time=open_time,
        open=float(row[1]),
        high=float(row[2]),
        low=float(row[3]),
        close=float(row[4]),
        volume=float(row[5]),
        close_time=close_time,
        quote_volume=float(row[7]),
        closed=rest_kline_closed(close_time, at_ms),
    )


def parse_filters(symbol_info: dict[str, Any]) -> dict[str, float]:
    out = {
        "tick_size": 0.00000001,
        "step_size": 0.00000001,
        "min_qty": 0.0,
        "min_notional": 5.0,
    }
    for f in symbol_info.get("filters", []):
        kind = f.get("filterType")
        if kind == "PRICE_FILTER":
            out["tick_size"] = float(f["tickSize"])
        elif kind == "LOT_SIZE":
            out["step_size"] = float(f["stepSize"])
            out["min_qty"] = float(f["minQty"])
        elif kind in ("MIN_NOTIONAL", "NOTIONAL"):
            out["min_notional"] = float(f.get("minNotional") or f.get("notional") or 5.0)
    return out


def round_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    precision = max(0, len(f"{step:.16f}".rstrip("0").split(".")[-1]) if "." in f"{step:.16f}" else 0)
    floored = (int(value / step)) * step
    return float(f"{floored:.{precision}f}")


def round_tick(value: float, tick: float) -> float:
    return round_step(value, tick)
