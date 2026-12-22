#!/usr/bin/env python3
"""Preuve papier : achat puis vente de 20 USDT sur le carnet réel DOGEUSDT.

N'envoie aucun ordre à Binance. À lancer contre le dashboard local déjà démarré,
ou en important le moteur si le serveur n'est pas joignable.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("SFK_BASE", "http://127.0.0.1:10000")
PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")


def main() -> None:
    if not PASSWORD:
        print(json.dumps({"ok": False, "error": "DASHBOARD_PASSWORD manquant"}, ensure_ascii=False))
        raise SystemExit(2)
    jar = CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login = urllib.request.Request(
        f"{BASE}/login",
        data=f"password={PASSWORD}".encode(),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    opener.open(login, timeout=15)
    req = urllib.request.Request(f"{BASE}/api/proof-trade", data=b"{}", method="POST")
    with opener.open(req, timeout=30) as resp:
        body = json.loads(resp.read().decode())
    print(json.dumps(body, indent=2, ensure_ascii=False))
    if not body.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
