"""Agent 8 — MAÎTRE.

Achète seulement si le signal est valide et que les agents 2 à 6 disent OUI.
Vérifie le solde, empêche les doublons, tient le journal.

Seul l'agent 8 achète.
"""

from __future__ import annotations

from sonfack_sfk.config import DATA_MAX_AGE_SECONDS, DECISION_LATENCY_BUDGET_MS, POSITION_SIZE_USDT
from sonfack_sfk.models import AgentVerdict


AGENT_NAME = "MAÎTRE"


def evaluate(
    symbol: str,
    *,
    scout_yes: bool,
    filtre: AgentVerdict,
    marche: AgentVerdict,
    tendance: AgentVerdict,
    sniper: AgentVerdict,
    risque: AgentVerdict,
    bot_cash_usdt: float,
    exchange_usdt_free: float,
    already_in_position: bool,
    pending_buy: bool,
    data_age_seconds: float,
    buys_halted: bool,
    decision_latency_ms: float,
) -> AgentVerdict:
    if buys_halted:
        return AgentVerdict(AGENT_NAME, False, "STOP actif : plus d'achat")
    if not scout_yes:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: signal SCOUT invalide")
    others = (filtre, marche, tendance, sniper, risque)
    refused = [v for v in others if not v.yes]
    if refused:
        names = ", ".join(v.agent for v in refused)
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: agents NON ({names}) — {refused[0].reason}",
        )
    if already_in_position or pending_buy:
        return AgentVerdict(AGENT_NAME, False, f"{symbol}: doublon empêché")
    if data_age_seconds > DATA_MAX_AGE_SECONDS:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: donnée de plus de 3 s ({data_age_seconds:.2f} s) = pas d'achat",
        )
    if decision_latency_ms >= DECISION_LATENCY_BUDGET_MS:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{symbol}: décision {decision_latency_ms:.1f} ms, budget 200 ms dépassé",
        )
    if bot_cash_usdt < POSITION_SIZE_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"solde bot {bot_cash_usdt:.2f} USDT < 20 USDT",
        )
    if exchange_usdt_free < POSITION_SIZE_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"solde démo {exchange_usdt_free:.2f} USDT < 20 USDT",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: signal valide, agents 2 à 6 OUI, achat 20 USDT (latence {decision_latency_ms:.1f} ms)",
    )
