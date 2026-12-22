#!/usr/bin/env python3
"""Achat puis vente TEST sur le compte Binance Spot DEMO.

Refuse proprement si BINANCE_API_KEY ou BINANCE_API_SECRET manque.
Enregistre la preuve : identifiants d'ordre, fills, frais, horodatages.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sonfack_sfk.binance.rest import DemoRest, parse_filters, round_step
from sonfack_sfk.binance.ws_api import DemoWsApi
from sonfack_sfk.config import PROOF_TRADE_QUOTE_USDT, assert_demo_only, binance_credentials

OUT = ROOT / "data" / "runtime" / "proof_trade.json"


def _now_ms() -> int:
    return int(time.time() * 1000)


async def run(symbol: str = "DOGEUSDT") -> dict:
    assert_demo_only()
    key, secret = binance_credentials()
    if not key or not secret:
        return {
            "ok": False,
            "refused": True,
            "error": "Clés API démo absentes : preuve refusée, aucun ordre envoyé",
            "ts_ms": _now_ms(),
        }
    rest = DemoRest()
    ws = DemoWsApi()
    started = _now_ms()
    try:
        await ws.connect()
        info = await rest.exchange_info()
        mapping = {row["symbol"]: row for row in info.get("symbols", [])}
        if symbol not in mapping:
            raise RuntimeError(f"{symbol} absent du compte démo")
        filters = parse_filters(mapping[symbol])
        buy = await ws.market_buy_quote(symbol, PROOF_TRADE_QUOTE_USDT, f"proofb{started}")
        qty = float(buy.get("executedQty") or 0)
        base = mapping[symbol].get("baseAsset") or symbol.replace("USDT", "")
        commission_base = 0.0
        for fill in buy.get("fills") or []:
            if fill.get("commissionAsset") == base:
                commission_base += float(fill.get("commission") or 0)
        sell_qty = round_step(max(0.0, qty - commission_base), filters["step_size"])
        if sell_qty <= 0:
            raise RuntimeError(f"achat sans quantité vendable: {buy}")
        sell = await ws.market_sell_qty(symbol, f"{sell_qty:.8f}".rstrip("0").rstrip("."), f"proofs{started}")
        finished = _now_ms()
        proof = {
            "ok": True,
            "refused": False,
            "symbol": symbol,
            "started_ms": started,
            "finished_ms": finished,
            "buy_order_id": buy.get("orderId"),
            "sell_order_id": sell.get("orderId"),
            "buy_fills": buy.get("fills") or [],
            "sell_fills": sell.get("fills") or [],
            "buy_qty": buy.get("executedQty"),
            "sell_qty": sell.get("executedQty"),
            "buy_quote": buy.get("cummulativeQuoteQty"),
            "sell_quote": sell.get("cummulativeQuoteQty"),
            "buy_transact_time": buy.get("transactTime"),
            "sell_transact_time": sell.get("transactTime"),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(proof, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return proof
    finally:
        await ws.close()
        await rest.close()


def main() -> None:
    proof = asyncio.run(run())
    print(json.dumps(proof, indent=2, ensure_ascii=False))
    if proof.get("refused"):
        raise SystemExit(2)
    if not proof.get("ok"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
