"""Exécution papier : fills réalistes sur le carnet réel, sans ordre Binance.

Les prix viennent uniquement du carnet public. Aucun prix n'est inventé.
Frais 0,1 % par ordre. Taille de lot et notionnel minimum respectés.
"""

from __future__ import annotations

from typing import Any

from sonfack_sfk.binance.rest import round_step
from sonfack_sfk.config import FEE_RATE, GROK_SLIPPAGE


class PaperFillError(RuntimeError):
    """Le carnet réel ne permet pas d'exécuter l'ordre selon les filtres."""


def _levels(raw: list[Any]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for row in raw or []:
        price = float(row[0])
        qty = float(row[1])
        if price > 0 and qty > 0:
            out.append((price, qty))
    return out


def walk_asks_for_quote(asks: list[Any], quote_budget: float) -> tuple[float, float]:
    """Achète au marché en parcourant les asks. Retourne (quantité, quote dépensée)."""
    remaining = float(quote_budget)
    qty = 0.0
    spent = 0.0
    for price, avail in _levels(asks):
        if remaining <= 1e-12:
            break
        take_quote = min(remaining, price * avail)
        take_qty = take_quote / price
        qty += take_qty
        spent += take_quote
        remaining -= take_quote
    return qty, spent


def walk_asks_for_qty(asks: list[Any], qty_wanted: float) -> tuple[float, float]:
    """Retourne (quote dépensée, quantité obtenue) pour une quantité cible."""
    left = float(qty_wanted)
    spent = 0.0
    filled = 0.0
    for price, avail in _levels(asks):
        if left <= 1e-12:
            break
        take = min(left, avail)
        spent += take * price
        filled += take
        left -= take
    return spent, filled


def walk_bids_for_qty(bids: list[Any], qty_wanted: float) -> tuple[float, float]:
    """Vend au marché en parcourant les bids. Retourne (quote reçue, quantité vendue)."""
    left = float(qty_wanted)
    proceeds = 0.0
    filled = 0.0
    for price, avail in _levels(bids):
        if left <= 1e-12:
            break
        take = min(left, avail)
        proceeds += take * price
        filled += take
        left -= take
    return proceeds, filled


def simulate_market_buy(
    asks: list[Any],
    quote_budget: float,
    *,
    step_size: float,
    min_qty: float,
    min_notional: float,
) -> dict[str, float]:
    raw_qty, _spent = walk_asks_for_quote(asks, quote_budget)
    qty = round_step(raw_qty, step_size)
    if qty <= 0 or qty + 1e-12 < min_qty:
        raise PaperFillError("quantité sous le lot minimum après parcours des asks")
    spent, filled = walk_asks_for_qty(asks, qty)
    if filled + 1e-12 < qty:
        raise PaperFillError("asks insuffisants pour la quantité arrondie")
    if spent + 1e-12 < min_notional:
        raise PaperFillError(f"notionnel {spent:.4f} < minimum {min_notional}")
    fee = spent * FEE_RATE
    return {
        "qty": qty,
        "quote": spent,
        "price": spent / qty,
        "fee": fee,
    }


def simulate_market_sell(
    bids: list[Any],
    qty_wanted: float,
    *,
    step_size: float,
    min_qty: float,
    min_notional: float,
) -> dict[str, float]:
    qty = round_step(qty_wanted, step_size)
    if qty <= 0 or qty + 1e-12 < min_qty:
        raise PaperFillError("quantité de vente sous le lot minimum")
    proceeds, filled = walk_bids_for_qty(bids, qty)
    filled = round_step(filled, step_size)
    if filled <= 0:
        raise PaperFillError("bids insuffisants, aucun prix inventé")
    # Recalcule le produit sur la quantité arrondie réellement vendable.
    proceeds, filled_again = walk_bids_for_qty(bids, filled)
    if filled_again + 1e-12 < filled:
        filled = round_step(filled_again, step_size)
        proceeds, filled = walk_bids_for_qty(bids, filled)
    if filled <= 0:
        raise PaperFillError("bids insuffisants après arrondi")
    if proceeds + 1e-12 < min_notional and filled + 1e-12 >= qty:
        raise PaperFillError(f"notionnel de vente {proceeds:.4f} < minimum {min_notional}")
    fee = proceeds * FEE_RATE
    return {
        "qty": filled,
        "quote": proceeds,
        "price": proceeds / filled,
        "fee": fee,
        "partial": filled + 1e-12 < qty,
    }


def simulate_grok_buy(
    ask: float,
    quote_budget: float,
    *,
    step_size: float,
    min_qty: float,
    min_notional: float,
    slippage: float = GROK_SLIPPAGE,
) -> dict[str, float]:
    """Achat papier au ask réel, glissement 0,05 %, frais 0,1 %."""
    if ask <= 0:
        raise PaperFillError("ask réel absent, aucun prix inventé")
    price = ask * (1.0 + slippage)
    qty = round_step(quote_budget / price, step_size)
    if qty <= 0 or qty + 1e-12 < min_qty:
        raise PaperFillError("quantité sous le lot minimum")
    spent = qty * price
    if spent + 1e-12 < min_notional:
        raise PaperFillError(f"notionnel {spent:.4f} < minimum {min_notional}")
    fee = spent * FEE_RATE
    return {"qty": qty, "quote": spent, "price": price, "fee": fee, "ask": ask}


def simulate_grok_sell(
    bid: float,
    qty_wanted: float,
    *,
    step_size: float,
    min_qty: float,
    slippage: float = GROK_SLIPPAGE,
) -> dict[str, float]:
    """Vente papier au bid réel, glissement 0,05 %, frais 0,1 %."""
    if bid <= 0:
        raise PaperFillError("bid réel absent, aucun prix inventé")
    qty = round_step(qty_wanted, step_size)
    if qty <= 0 or qty + 1e-12 < min_qty:
        raise PaperFillError("quantité de vente sous le lot minimum")
    price = bid * (1.0 - slippage)
    proceeds = qty * price
    fee = proceeds * FEE_RATE
    return {"qty": qty, "quote": proceeds, "price": price, "fee": fee, "bid": bid, "partial": False}
