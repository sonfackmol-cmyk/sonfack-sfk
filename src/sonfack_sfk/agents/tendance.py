"""Agent 4 — TENDANCE.

Exige M5 EMA9 > EMA21 et M15 au-dessus de l'EMA50.
"""

from __future__ import annotations

from typing import Sequence

from sonfack_sfk.config import TREND_EMA_FAST, TREND_EMA_M15, TREND_EMA_SLOW
from sonfack_sfk.indicators import ema
from sonfack_sfk.models import AgentVerdict, Candle


AGENT_NAME = "TENDANCE"


def evaluate(
    symbol: str,
    candles_m5: Sequence[Candle],
    candles_m15: Sequence[Candle],
    last_price: float,
) -> AgentVerdict:
    m5 = [c.close for c in candles_m5 if c.closed]
    m15 = [c.close for c in candles_m15 if c.closed]
    ema9 = ema(m5, TREND_EMA_FAST)
    ema21 = ema(m5, TREND_EMA_SLOW)
    ema50 = ema(m15, TREND_EMA_M15)
    if ema9 is None or ema21 is None:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: EMA M5 indisponibles")
    if ema50 is None:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: EMA50 M15 indisponible")
    if not (ema9 > ema21):
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: M5 EMA9 {ema9:.8f} <= EMA21 {ema21:.8f}",
        )
    m15_price = last_price if last_price > 0 else (m15[-1] if m15 else 0.0)
    if m15_price <= ema50:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: M15 {m15_price:.8f} pas au-dessus de l'EMA50 {ema50:.8f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: M5 EMA9 > EMA21 et M15 au-dessus de l'EMA50",
    )
