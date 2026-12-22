"""Liste des meme coins USDT, vérifiée chaque jour contre exchangeInfo."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from sonfack_sfk.config import MEME_LIST_PATH


def load_meme_list(path: Path | None = None) -> dict[str, Any]:
    target = path or MEME_LIST_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def save_meme_list(data: dict[str, Any], path: Path | None = None) -> None:
    target = path or MEME_LIST_PATH
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def verify_against_exchange(
    exchange_symbols: dict[str, dict[str, Any]],
    path: Path | None = None,
) -> dict[str, Any]:
    """Conserve uniquement les paires USDT encore TRADING. N'ajoute pas de coin hors liste."""
    data = load_meme_list(path)
    kept: list[str] = []
    removed: list[dict[str, str]] = []
    for symbol in data.get("symbols", []):
        info = exchange_symbols.get(symbol)
        if not info:
            removed.append({"symbol": symbol, "reason": "retirée"})
            continue
        status = str(info.get("status", "")).upper()
        quote = str(info.get("quoteAsset", "")).upper()
        spot = bool(info.get("isSpotTradingAllowed", True))
        if quote != "USDT" or status != "TRADING" or not spot:
            removed.append({"symbol": symbol, "reason": f"suspendue ou retirée ({status})"})
            continue
        kept.append(symbol)
    data["symbols"] = kept
    data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    data["last_removed"] = removed
    save_meme_list(data, path)
    return data


def needs_daily_check(data: dict[str, Any], today_utc: str) -> bool:
    updated = str(data.get("updated_at", ""))[:10]
    return updated != today_utc
