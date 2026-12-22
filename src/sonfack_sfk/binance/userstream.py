"""Flux utilisateur démo pour les exécutions (fills, OCO)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Awaitable, Callable, Optional

import websockets

from sonfack_sfk.binance.rest import DemoRest
from sonfack_sfk.config import DEMO_STREAM, assert_demo_only

log = logging.getLogger("sonfack.userstream")

Handler = Callable[[dict[str, Any]], Awaitable[None]]


class DemoUserStream:
    def __init__(self, rest: DemoRest, on_message: Handler) -> None:
        assert_demo_only()
        self.rest = rest
        self.on_message = on_message
        self._task: Optional[asyncio.Task] = None
        self._keep: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()
        self.listen_key = ""

    async def start(self) -> None:
        self._stop.clear()
        self._task = asyncio.create_task(self._run())
        self._keep = asyncio.create_task(self._keepalive())

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
        if self._keep:
            self._keep.cancel()

    async def _keepalive(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=30 * 60)
            except asyncio.TimeoutError:
                if self.listen_key:
                    try:
                        await self.rest.keepalive_listen_key(self.listen_key)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("keepalive listenKey: %s", exc)

    async def _run(self) -> None:
        delay = 1.0
        while not self._stop.is_set():
            try:
                self.listen_key = await self.rest.create_listen_key()
                url = f"{DEMO_STREAM}/{self.listen_key}"
                async with websockets.connect(url, ping_interval=15, ping_timeout=20) as ws:
                    delay = 1.0
                    async for raw in ws:
                        await self.on_message(json.loads(raw))
            except asyncio.CancelledError:
                break
            except Exception as exc:  # noqa: BLE001
                log.warning("User stream coupé (%s), reconnexion", exc)
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
                delay = min(delay * 2, 30.0)
