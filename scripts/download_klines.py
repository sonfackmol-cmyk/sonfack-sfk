#!/usr/bin/env python3
"""Télécharge les klines M1 historiques Binance (data.binance.vision).

La démo n'a pas 6 mois d'historique : archives publiques mainnet.
Les séries M5 et M15 sont reconstruites à partir du M1.
"""

from __future__ import annotations

import io
import json
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "klines"
MEME = json.loads((ROOT / "data" / "meme_coins.json").read_text())["symbols"]
SYMBOLS = ["BTCUSDT", *MEME]
MONTHS = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
DAYS_DEC = [f"2026-12-{d:02d}" for d in range(1, 22)]
INTERVAL = "1m"


def fetch(url: str) -> bytes | None:
    try:
        with urlopen(url, timeout=60) as resp:
            return resp.read()
    except Exception as exc:  # noqa: BLE001
        print("skip", url, exc)
        return None


def unzip_csv(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        return zf.read(zf.namelist()[0]).decode("utf-8")


def download_symbol(symbol: str) -> str:
    chunks: list[str] = []
    for month in MONTHS:
        url = (
            f"https://data.binance.vision/data/spot/monthly/klines/"
            f"{symbol}/{INTERVAL}/{symbol}-{INTERVAL}-{month}.zip"
        )
        raw = fetch(url)
        if raw:
            chunks.append(unzip_csv(raw))
    for day in DAYS_DEC:
        url = (
            f"https://data.binance.vision/data/spot/daily/klines/"
            f"{symbol}/{INTERVAL}/{symbol}-{INTERVAL}-{day}.zip"
        )
        raw = fetch(url)
        if raw:
            chunks.append(unzip_csv(raw))
    if not chunks:
        return f"AUCUNE donnée {symbol}"
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"{symbol}-1m.csv"
    dest.write_text("".join(chunks), encoding="utf-8")
    return f"ok {symbol} {dest.stat().st_size} octets"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(download_symbol, s) for s in SYMBOLS]
        for fut in as_completed(futs):
            print(fut.result())


if __name__ == "__main__":
    main()
