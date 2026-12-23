"""Agent 8 — MAÎTRE.

Seul à acheter, si FIBONACCI dit ENTRÉE et que les agents 2, 3, 4 et 6 disent OUI.
Achat au marché immédiat. Annuler si le prix dépasse de plus de 0,3 % la clôture d'entrée.
Pas d'ordre en double.
"""

from __future__ import annotations

from typing import Optional

from sonfack_sfk.config import (
    DATA_MAX_AGE_SECONDS,
    DECISION_LATENCY_BUDGET_MS,
    MASTER_MAX_ABOVE_ENTRY_PCT,
    POSITION_SIZE_USDT,
)
from sonfack_sfk.models import AgentVerdict


AGENT_NAME = "MAÎTRE"


def _no(reason: str, rule: str, value: str = "", threshold: str = "") -> AgentVerdict:
    return AgentVerdict(AGENT_NAME, False, reason, rule=rule, value=value, threshold=threshold)


def evaluate(
    symbol: str,
    *,
    scout_yes: bool,
    filtre: AgentVerdict,
    marche: AgentVerdict,
    tendance: AgentVerdict,
    fibonacci: AgentVerdict,
    risque: AgentVerdict,
    bot_cash_usdt: float,
    exchange_usdt_free: float,
    already_in_position: bool,
    pending_buy: bool,
    data_age_seconds: float,
    buys_halted: bool,
    decision_latency_ms: float,
    entry_close: Optional[float] = None,
    last_price: Optional[float] = None,
) -> AgentVerdict:
    if buys_halted:
        return _no("STOP actif : plus d'achat", "STOP")
    if not scout_yes:
        return _no(f"{symbol}: signal SCOUT invalide", "signal SCOUT")
    if not fibonacci.yes or "ENTRÉE" not in fibonacci.reason:
        return _no(
            f"{symbol}: FIBONACCI ne dit pas ENTRÉE — {fibonacci.reason}",
            "FIBONACCI ENTRÉE",
            fibonacci.reason,
            "ENTRÉE",
        )
    others = (filtre, marche, tendance, risque)
    refused = [v for v in others if not v.yes]
    if refused:
        names = ", ".join(v.agent for v in refused)
        return _no(
            f"{symbol}: agents NON ({names}) — {refused[0].reason}",
            "agents 2, 3, 4, 6",
            names,
            "OUI",
        )
    if already_in_position or pending_buy:
        return _no(f"{symbol}: doublon empêché", "pas d'ordre en double", symbol, "0")
    if data_age_seconds > DATA_MAX_AGE_SECONDS:
        return _no(
            f"{symbol}: donnée de plus de 3 s ({data_age_seconds:.2f} s) = pas d'achat",
            "donnée de plus de 3 s",
            f"{data_age_seconds:.2f}",
            "3",
        )
    if decision_latency_ms >= DECISION_LATENCY_BUDGET_MS:
        return _no(
            f"{symbol}: décision {decision_latency_ms:.1f} ms, budget 200 ms dépassé",
            "latence",
            f"{decision_latency_ms:.1f}",
            "200",
        )
    if bot_cash_usdt < POSITION_SIZE_USDT:
        return _no(
            f"solde bot {bot_cash_usdt:.2f} USDT < 20 USDT",
            "solde bot",
            f"{bot_cash_usdt:.2f}",
            "20",
        )
    if exchange_usdt_free < POSITION_SIZE_USDT:
        return _no(
            f"solde démo {exchange_usdt_free:.2f} USDT < 20 USDT",
            "solde démo",
            f"{exchange_usdt_free:.2f}",
            "20",
        )
    if entry_close is not None and last_price is not None and entry_close > 0:
        ceiling = entry_close * (1.0 + MASTER_MAX_ABOVE_ENTRY_PCT / 100.0)
        if last_price > ceiling + 1e-15:
            deviation = (last_price / entry_close - 1.0) * 100.0
            return _no(
                (
                    f"{symbol}: prix {last_price:.8f} dépasse de {deviation:.3f} % "
                    f"la clôture d'entrée {entry_close:.8f} (max 0,3 %)"
                ),
                "prix > 0,3 % au-dessus de la clôture d'entrée",
                f"{deviation:.3f}",
                "0.3",
            )
    return AgentVerdict(
        AGENT_NAME,
        True,
        (
            f"{symbol}: FIBONACCI dit ENTRÉE, agents 2, 3, 4 et 6 OUI, "
            f"achat 20 USDT (latence {decision_latency_ms:.1f} ms)"
        ),
        rule="achat marché",
        value="20",
        threshold="20",
    )


def evaluate_grok(
    symbol: str,
    *,
    risque: AgentVerdict,
    bot_cash_usdt: float,
    stake_usdt: float,
    already_in_position: bool,
    pending_buy: bool,
    data_age_seconds: float,
    buys_halted: bool,
) -> AgentVerdict:
    """Seul le maître achète. En mode GROK, l'ordre vient de l'API, pas de V3."""
    if buys_halted:
        return _no("STOP actif : plus d'achat", "STOP")
    if data_age_seconds > DATA_MAX_AGE_SECONDS:
        return _no(
            f"{symbol}: donnée trop ancienne ({data_age_seconds:.2f} s)",
            "donnée de plus de 3 s",
            f"{data_age_seconds:.2f}",
            "3",
        )
    if already_in_position or pending_buy:
        return _no(f"{symbol}: position ou ordre déjà en cours", "doublon")
    if not risque.yes:
        return _no(f"{symbol}: risque NON — {risque.reason}", risque.rule or "risque", risque.value, risque.threshold)
    if bot_cash_usdt + 1e-12 < stake_usdt:
        return _no(
            f"capital bot insuffisant ({bot_cash_usdt:.2f} < {stake_usdt:.2f})",
            "capital bot",
            f"{bot_cash_usdt:.2f}",
            f"{stake_usdt:.2f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"{symbol}: achat GROK {stake_usdt:.2f} USDT au marché papier",
        rule="achat GROK",
        value=f"{stake_usdt:.2f}",
        threshold="20",
    )
