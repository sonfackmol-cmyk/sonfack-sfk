"""Agent 3 — MARCHÉ.

Refuse si BTC perd plus de 0,8 % en 15 min ou clôture M15 sous son EMA50.
"""

from __future__ import annotations

from typing import Optional, Sequence

from sonfack_sfk.config import MARKET_BTC_DROP_15M_PCT, MARKET_BTC_EMA_PERIOD
from sonfack_sfk.indicators import ema
from sonfack_sfk.models import AgentVerdict, Candle


AGENT_NAME = "MARCHÉ"


def evaluate(
    *,
    btc_price: float,
    btc_price_15m_ago: Optional[float],
    btc_m15: Sequence[Candle],
) -> AgentVerdict:
    if btc_price_15m_ago is None or btc_price_15m_ago <= 0 or btc_price <= 0:
        return AgentVerdict(AGENT_NAME, False, "BTC: prix 15 min indisponible")
    change = (btc_price / btc_price_15m_ago - 1.0) * 100.0
    if change < -MARKET_BTC_DROP_15M_PCT - 1e-9:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"BTC perd {abs(change):.2f} % en 15 min > 0,8 %",
        )
    closed = [c for c in btc_m15 if c.closed]
    closes = [c.close for c in closed]
    ema50 = ema(closes, MARKET_BTC_EMA_PERIOD)
    if ema50 is None:
        return AgentVerdict(AGENT_NAME, False, "BTC: EMA50 M15 indisponible")
    last_close = closed[-1].close
    if last_close < ema50:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"BTC clôture M15 {last_close:.2f} sous son EMA50 {ema50:.2f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"BTC stable ({change:.2f} % / 15 min), M15 au-dessus de l'EMA50",
    )
