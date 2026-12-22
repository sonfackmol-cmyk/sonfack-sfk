"""Alertes Telegram en français."""

from __future__ import annotations

import logging

import aiohttp

from sonfack_sfk.config import telegram_credentials

log = logging.getLogger("sonfack.telegram")


class TelegramAlerter:
    def __init__(self) -> None:
        self.token, self.chat_id = telegram_credentials()
        self.on_alert = None

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    async def send(self, text: str) -> None:
        if self.on_alert is not None:
            try:
                self.on_alert(text)
            except Exception as exc:  # noqa: BLE001
                log.warning("alerte locale: %s", exc)
        if not self.enabled:
            return
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload = {"chat_id": self.chat_id, "text": text}
        try:
            timeout = aiohttp.ClientTimeout(total=8)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, json=payload) as resp:
                    if resp.status >= 300:
                        body = await resp.text()
                        log.warning("Telegram HTTP %s: %s", resp.status, body[:200])
        except Exception as exc:  # noqa: BLE001
            log.warning("Telegram indisponible: %s", exc)
