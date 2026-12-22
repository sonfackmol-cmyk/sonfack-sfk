#!/usr/bin/env python3
"""Watchdog externe : vérifie /healthz et alerte Telegram si le bot est down.

À lancer hors de la machine du bot, par exemple healthchecks.io (gratuit)
ou un cron UptimeRobot. Ce script sert aussi de contrôle manuel.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    url = os.environ.get("HEALTH_URL", "").rstrip("/")
    if not url:
        print("HEALTH_URL manquant", file=sys.stderr)
        return 2
    if not url.endswith("/healthz"):
        url = url + "/healthz"
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            ok = resp.status == 200 and body.get("ok") is True
    except Exception as exc:  # noqa: BLE001
        ok = False
        body = {"error": str(exc)}
    if ok:
        print("ok", body)
        return 0
    text = f"SONFACK SFK — ALERTE: le bot ne répond plus ({url}) {body}"
    print(text, file=sys.stderr)
    if token and chat:
        payload = json.dumps({"chat_id": chat, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(req, timeout=15).read()
        except urllib.error.URLError as exc:
            print("telegram", exc, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
