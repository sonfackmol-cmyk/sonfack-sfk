"""Ordres via WebSocket API démo : wss://demo-ws-api.binance.com/ws-api/v3."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any, Optional

import websockets

from sonfack_sfk.binance.auth import sign_params
from sonfack_sfk.config import DEMO_WS_API, assert_demo_only, binance_credentials


class DemoWsApi:
    def __init__(self) -> None:
        assert_demo_only()
        self.url = DEMO_WS_API
        self.key, self.secret = binance_credentials()
        self._ws: Any = None
        self._lock = asyncio.Lock()
        self._pending: dict[str, asyncio.Future] = {}
        self._reader_task: Optional[asyncio.Task] = None

    async def connect(self) -> None:
        assert_demo_only()
        if self._ws is not None:
            return
        self._ws = await websockets.connect(self.url, ping_interval=15, ping_timeout=15, max_size=2**23)
        self._reader_task = asyncio.create_task(self._reader())

    async def close(self) -> None:
        if self._reader_task:
            self._reader_task.cancel()
        if self._ws is not None:
            await self._ws.close()
        self._ws = None

    async def _ensure(self) -> None:
        if self._ws is None:
            await self.connect()

    async def _reader(self) -> None:
        assert self._ws is not None
        try:
            async for raw in self._ws:
                msg = json.loads(raw)
                req_id = str(msg.get("id", ""))
                fut = self._pending.pop(req_id, None)
                if fut and not fut.done():
                    fut.set_result(msg)
        except Exception:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(RuntimeError("WebSocket API déconnectée"))
            self._pending.clear()
            self._ws = None

    async def request(self, method: str, params: dict[str, Any], signed: bool = True) -> dict[str, Any]:
        assert_demo_only()
        await self._ensure()
        payload_params = dict(params)
        if signed:
            if not self.key or not self.secret:
                raise RuntimeError("Clés API démo manquantes")
            payload_params["apiKey"] = self.key
            payload_params["timestamp"] = int(time.time() * 1000)
            payload_params["recvWindow"] = 5000
            payload_params["signature"] = sign_params(payload_params, self.secret)
        req_id = str(uuid.uuid4())
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[req_id] = fut
        async with self._lock:
            assert self._ws is not None
            await self._ws.send(json.dumps({"id": req_id, "method": method, "params": payload_params}))
        msg = await asyncio.wait_for(fut, timeout=10)
        status = int(msg.get("status", 0))
        if status != 200:
            raise RuntimeError(f"WS API {method} status {status}: {msg}")
        return msg.get("result", msg)

    async def market_buy_quote(self, symbol: str, quote_usdt: float, client_id: str) -> dict[str, Any]:
        return await self.request(
            "order.place",
            {
                "symbol": symbol,
                "side": "BUY",
                "type": "MARKET",
                "quoteOrderQty": f"{quote_usdt:.8f}".rstrip("0").rstrip("."),
                "newClientOrderId": client_id,
                "newOrderRespType": "FULL",
            },
        )

    async def market_sell_qty(self, symbol: str, quantity: str, client_id: str) -> dict[str, Any]:
        return await self.request(
            "order.place",
            {
                "symbol": symbol,
                "side": "SELL",
                "type": "MARKET",
                "quantity": quantity,
                "newClientOrderId": client_id,
                "newOrderRespType": "FULL",
            },
        )

    async def place_oco_sell(
        self,
        symbol: str,
        quantity: str,
        tp_price: str,
        sl_price: str,
        list_id: str,
    ) -> dict[str, Any]:
        # Vente : above = take profit, below = stop loss
        return await self.request(
            "orderList.place.oco",
            {
                "symbol": symbol,
                "side": "SELL",
                "quantity": quantity,
                "aboveType": "LIMIT_MAKER",
                "abovePrice": tp_price,
                "belowType": "STOP_LOSS",
                "belowStopPrice": sl_price,
                "listClientOrderId": list_id,
                "newOrderRespType": "RESULT",
            },
        )

    async def cancel_order_list(self, symbol: str, order_list_id: int) -> dict[str, Any]:
        return await self.request(
            "orderList.cancel",
            {"symbol": symbol, "orderListId": order_list_id},
        )

    async def cancel_open_orders(self, symbol: str) -> dict[str, Any]:
        return await self.request("openOrders.cancelAll", {"symbol": symbol})
