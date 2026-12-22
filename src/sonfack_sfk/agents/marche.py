"""Agent 3 — MARCHÉ.

Refuse si plus de la moitié des meme coins surveillés perdent plus de 2 % sur 15 min.
Aucun filtre sur le BTC.
"""

from __future__ import annotations

from typing import Optional, Sequence

from sonfack_sfk.config import MARKET_MEME_DROP_15M_PCT
from sonfack_sfk.models import AgentVerdict


AGENT_NAME = "MARCHÉ"


def evaluate(changes_15m_pct: Sequence[Optional[float]]) -> AgentVerdict:
    watched = len(changes_15m_pct)
    if watched == 0:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "aucun meme coin surveillé",
            rule="meme coins surveillés",
            value="0",
            threshold="1",
        )
    losers = 0
    for change in changes_15m_pct:
        if change is not None and change < -MARKET_MEME_DROP_15M_PCT - 1e-9:
            losers += 1
    if losers > watched / 2:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{losers}/{watched} meme coins perdent plus de 2 % sur 15 min",
            rule="moitié des meme coins < -2 % / 15 min",
            value=f"{losers}/{watched}",
            threshold=f"{watched / 2:.1f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{losers}/{watched} meme coins perdent plus de 2 % sur 15 min",
        rule="moitié des meme coins < -2 % / 15 min",
        value=f"{losers}/{watched}",
        threshold=f"{watched / 2:.1f}",
    )
