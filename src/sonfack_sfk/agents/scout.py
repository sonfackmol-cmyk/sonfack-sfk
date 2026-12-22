"""Agent 1 — SCOUT.

Surveille TOUS les meme coins USDT disponibles (liste en fichier, vérifiée
chaque jour). Signal : bougie M1 clôturée verte avec volume >= 3 x la moyenne
des 20 précédentes. Priorité au plus fort ratio.
"""

from __future__ import annotations

from typing import Optional, Sequence

from sonfack_sfk.config import SCOUT_VOLUME_LOOKBACK, SCOUT_VOLUME_MULT
from sonfack_sfk.models import AgentVerdict, Candle


AGENT_NAME = "SCOUT"


def volume_ratio(candles: Sequence[Candle]) -> Optional[float]:
    """Ratio volume de la dernière bougie clôturée / moyenne des 20 précédentes."""
    closed = [c for c in candles if c.closed]
    if len(closed) < SCOUT_VOLUME_LOOKBACK + 1:
        return None
    last = closed[-1]
    prev = closed[-(SCOUT_VOLUME_LOOKBACK + 1) : -1]
    avg = sum(c.volume for c in prev) / SCOUT_VOLUME_LOOKBACK
    if avg <= 0:
        return None
    return last.volume / avg


def evaluate(symbol: str, candles_m1: Sequence[Candle]) -> AgentVerdict:
    closed = [c for c in candles_m1 if c.closed]
    if len(closed) < SCOUT_VOLUME_LOOKBACK + 1:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: historique M1 insuffisant ({len(closed)} bougies)",
            rule="historique M1",
            value=str(len(closed)),
            threshold=str(SCOUT_VOLUME_LOOKBACK + 1),
        )
    last = closed[-1]
    if not last.is_green:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: bougie M1 non verte",
            rule="bougie M1 verte",
            value=f"{last.close:.8f}",
            threshold=f"> {last.open:.8f}",
        )
    ratio = volume_ratio(closed)
    if ratio is None:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: moyenne de volume nulle", rule="volume", value="0", threshold="3")
    if ratio < SCOUT_VOLUME_MULT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: volume {ratio:.2f}x < {SCOUT_VOLUME_MULT:.0f}x la moyenne des 20 précédentes",
            rule="volume >= 3x",
            value=f"{ratio:.2f}",
            threshold="3",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: bougie M1 verte, volume {ratio:.2f}x >= {SCOUT_VOLUME_MULT:.0f}x",
        rule="volume >= 3x",
        value=f"{ratio:.2f}",
        threshold="3",
    )


def rank_signals(verdicts: list[tuple[str, AgentVerdict, float]]) -> list[tuple[str, AgentVerdict, float]]:
    """Priorité au plus fort ratio de volume."""
    accepted = [item for item in verdicts if item[1].yes]
    accepted.sort(key=lambda item: item[2], reverse=True)
    return accepted
