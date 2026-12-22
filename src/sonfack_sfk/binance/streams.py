"""Flux marché démo : wss://demo-stream.binance.com/ws avec reconnexion."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable, Optional

import websockets

from sonfack_sfk.config import DEMO_STREAM, PUBLIC_STREAM_BASES, assert_demo_only, assert_public_market_url

log = logging.getLogger("sonfack.streams")

Handler = Callable[[dict[str, Any]], Awaitable[None]]


class DemoStreams:
    def __init__(self, on_message: Handler) -> None:
        assert_demo_only()
        self.url = DEMO_STREAM
        self.on_message = on_message
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._ws: Any = None
        self._wanted: list[str] = []
        self.connected = False
        self.last_msg_ms = 0

    def set_streams(self, streams: list[str]) -> None:
        self._wanted = streams

    async def start(self) -> None:
        self._stop.clear()
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stop.set()
        if self._ws is not None:
            await self._ws.close()
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        delay = 1.0
        while not self._stop.is_set():
            try:
                assert_demo_only()
                async with websockets.connect(
                    self.url, ping_interval=15, ping_timeout=20, max_size=2**23
                ) as ws:
                    self._ws = ws
                    self.connected = True
                    delay = 1.0
                    if self._wanted:
                        # Binance limite ~100-200 streams par SUBSCRIBE ; on découpe.
                        chunk = 80
                        for i in range(0, len(self._wanted), chunk):
                            await ws.send(
                                json.dumps(
                                    {
                                        "method": "SUBSCRIBE",
                                        "params": self._wanted[i : i + chunk],
                                        "id": i + 1,
                                    }
                                )
                            )
                    async for raw in ws:
                        self.last_msg_ms = int(asyncio.get_event_loop().time() * 1000)
                        msg = json.loads(raw)
                        if "result" in msg and "id" in msg:
                            continue
                        data = msg.get("data", msg)
                        await self.on_message(data)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                self.connected = False
                log.warning("Flux démo coupé (%s), reconnexion dans %.0fs", exc, delay)
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 30.0)
        self.connected = False


class PublicStreams(DemoStreams):
    """Flux marché publics Binance. Aucune clé. Bascule vers le miroir public si besoin."""

    def __init__(self, on_message: Handler) -> None:
        self.url = PUBLIC_STREAM_BASES[0]
        self._bases = list(PUBLIC_STREAM_BASES)
        self.on_message = on_message
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self._ws: Any = None
        self._wanted: list[str] = []
        self.connected = False
        self.last_msg_ms = 0

    async def _run(self) -> None:
        delay = 1.0
        base_index = 0
        while not self._stop.is_set():
            self.url = self._bases[base_index % len(self._bases)]
            try:
                assert_public_market_url(self.url)
                async with websockets.connect(
                    self.url, ping_interval=15, ping_timeout=20, max_size=2**23
                ) as ws:
                    self._ws = ws
                    self.connected = True
                    delay = 1.0
                    if self._wanted:
                        chunk = 80
                        for i in range(0, len(self._wanted), chunk):
                            await ws.send(
                                json.dumps(
                                    {
                                        "method": "SUBSCRIBE",
                                        "params": self._wanted[i : i + chunk],
                                        "id": i + 1,
                                    }
                                )
                            )
                    async for raw in ws:
                        self.last_msg_ms = int(asyncio.get_event_loop().time() * 1000)
                        msg = json.loads(raw)
                        if "result" in msg and "id" in msg:
                            continue
                        data = msg.get("data", msg)
                        await self.on_message(data)
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                self.connected = False
                base_index += 1
                log.warning("Flux public coupé (%s), reconnexion dans %.0fs", exc, delay)
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 30.0)
        self.connected = False
