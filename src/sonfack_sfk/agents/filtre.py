"""Agent 2 — FILTRE.

Refuse si volume 24h < 5 M USDT, spread > 0,15 %, moins de 2 000 USDT à la
vente dans les 0,5 % au-dessus du prix, hausse > 8 % en 15 min, paire
suspendue ou retirée.
"""

from __future__ import annotations

from typing import Optional, Sequence

from sonfack_sfk.config import (
    FILTER_MAX_RISE_15M_PCT,
    FILTER_MAX_SPREAD_PCT,
    FILTER_MIN_ASK_USDT,
    FILTER_MIN_ASK_USDT_WITHIN_PCT,
    FILTER_MIN_QUOTE_VOLUME_24H,
)
from sonfack_sfk.models import AgentVerdict, BookTop


AGENT_NAME = "FILTRE"


def ask_liquidity_usdt(
    asks: Sequence[tuple[float, float]],
    price: float,
    within_pct: float = FILTER_MIN_ASK_USDT_WITHIN_PCT,
) -> float:
    if price <= 0:
        return 0.0
    ceiling = price * (1.0 + within_pct / 100.0)
    total = 0.0
    for ask_price, qty in asks:
        # Uniquement les ventes au-dessus du prix, dans les 0,5 %.
        if price <= ask_price <= ceiling:
            total += ask_price * qty
    return total


def evaluate(
    symbol: str,
    *,
    quote_volume_24h: float,
    book: Optional[BookTop],
    asks: Sequence[tuple[float, float]],
    last_price: float,
    price_15m_ago: Optional[float],
    status: str,
) -> AgentVerdict:
    status_u = (status or "").upper()
    if status_u not in ("TRADING",):
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: paire suspendue ou retirée ({status or 'inconnu'})",
        )
    if quote_volume_24h < FILTER_MIN_QUOTE_VOLUME_24H:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: volume 24h {quote_volume_24h:.0f} USDT < 5 M USDT",
        )
    if book is None or book.bid <= 0 or book.ask <= 0:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: carnet indisponible")
    if book.spread_pct > FILTER_MAX_SPREAD_PCT + 1e-9:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: spread {book.spread_pct:.3f} % > 0,15 %",
        )
    liquidity = ask_liquidity_usdt(asks, last_price)
    if liquidity < FILTER_MIN_ASK_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: {liquidity:.0f} USDT à la vente dans les 0,5 % < 2 000 USDT",
        )
    if price_15m_ago is None or price_15m_ago <= 0:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: prix d'il y a 15 min indisponible")
    rise = (last_price / price_15m_ago - 1.0) * 100.0
    if rise > FILTER_MAX_RISE_15M_PCT + 1e-9:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: hausse {rise:.2f} % en 15 min > 8 %",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: liquide, spread {book.spread_pct:.3f} %, hausse 15 min {rise:.2f} %",
    )
