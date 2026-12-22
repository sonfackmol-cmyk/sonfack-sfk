"""Agent 4 — TENDANCE.

Exige M5 EMA9 > EMA21 et la dernière clôture M15 au-dessus de l'EMA50.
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
    last_price: float = 0.0,
) -> AgentVerdict:
    del last_price  # La règle lit la dernière clôture M15, pas le prix courant.
    m5 = [c.close for c in candles_m5 if c.closed]
    closed_m15 = [c for c in candles_m15 if c.closed]
    m15 = [c.close for c in closed_m15]
    ema9 = ema(m5, TREND_EMA_FAST)
    ema21 = ema(m5, TREND_EMA_SLOW)
    ema50 = ema(m15, TREND_EMA_M15)
    if ema9 is None or ema21 is None:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: EMA M5 indisponibles",
            rule="M5 EMA9 > EMA21",
            value=str(len(m5)),
            threshold="21",
        )
    if ema50 is None or not closed_m15:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: EMA50 M15 indisponible",
            rule="M15 clôture > EMA50",
            value=str(len(m15)),
            threshold="50",
        )
    if not (ema9 > ema21):
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: M5 EMA9 {ema9:.8f} <= EMA21 {ema21:.8f}",
            rule="M5 EMA9 > EMA21",
            value=f"{ema9:.8f}",
            threshold=f"{ema21:.8f}",
        )
    last_close = closed_m15[-1].close
    if last_close <= ema50:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: clôture M15 {last_close:.8f} pas au-dessus de l'EMA50 {ema50:.8f}",
            rule="M15 clôture > EMA50",
            value=f"{last_close:.8f}",
            threshold=f"{ema50:.8f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: M5 EMA9 > EMA21 et clôture M15 au-dessus de l'EMA50",
        rule="tendance",
        value=f"{last_close:.8f}",
        threshold=f"{ema50:.8f}",
    )
