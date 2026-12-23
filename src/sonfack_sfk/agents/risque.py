"""Agent 6 — RISQUE.

20 USDT par position, 2 positions max, 1 par paire. 2 pertes de suite :
pause 15 min. Perte du jour -5 USDT : pause 60 min. -10 USDT : arrêt
jusqu'au lendemain. Jamais de moyenne à la baisse ni de mise doublée.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from sonfack_sfk.config import (
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    MAX_POSITIONS,
    MAX_POSITIONS_PER_PAIR,
    POSITION_SIZE_USDT,
    RISK_CONSECUTIVE_LOSSES,
    RISK_CONSECUTIVE_PAUSE_SECONDS,
    RISK_DAILY_LOSS_PAUSE_SECONDS,
    RISK_DAILY_LOSS_PAUSE_USDT,
    RISK_DAILY_LOSS_STOP_USDT,
)
from sonfack_sfk.models import AgentVerdict


AGENT_NAME = "RISQUE"


@dataclass
class RiskState:
    open_symbols: list[str]
    bot_cash_usdt: float
    daily_pnl_net: float
    consecutive_losses: int
    pause_until_ms: int
    stopped_until_next_day: bool
    target_reached: bool
    now_ms: int
    last_stake_usdt: float = POSITION_SIZE_USDT
    requested_stake_usdt: float = POSITION_SIZE_USDT
    averaging_down: bool = False


def evaluate(symbol: str, state: RiskState) -> AgentVerdict:
    if state.requested_stake_usdt != POSITION_SIZE_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "mise doublée ou taille hors règle : 20 USDT par position uniquement",
            rule="20 USDT par trade",
            value=f"{state.requested_stake_usdt:.2f}",
            threshold="20",
        )
    if state.averaging_down:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "moyenne à la baisse interdite",
            rule="pas de moyenne à la baisse",
            value="oui",
            threshold="non",
        )
    if state.target_reached or state.daily_pnl_net >= DAILY_TARGET_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "objectif du jour +30 USDT net atteint : plus d'achat jusqu'à 00:00 heure du Koweït",
            rule="+30 USDT",
            value=f"{state.daily_pnl_net:.2f}",
            threshold="30",
        )
    if state.stopped_until_next_day or state.daily_pnl_net <= -RISK_DAILY_LOSS_STOP_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "perte du jour -10 USDT : arrêt jusqu'au lendemain",
            rule="-10 USDT",
            value=f"{state.daily_pnl_net:.2f}",
            threshold="-10",
        )
    if state.now_ms < state.pause_until_ms:
        remaining = max(0, (state.pause_until_ms - state.now_ms) // 1000)
        if state.consecutive_losses >= RISK_CONSECUTIVE_LOSSES:
            return AgentVerdict(
                AGENT_NAME,
                False,
                f"2 pertes de suite : pause 15 min, encore {remaining} s",
                rule="2 pertes de suite",
                value=str(state.consecutive_losses),
                threshold="2",
            )
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"pause risque encore {remaining} s",
            rule="pause risque",
            value=str(remaining),
            threshold="0",
        )
    if len(state.open_symbols) >= MAX_POSITIONS:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "2 positions max déjà ouvertes",
            rule="2 positions max",
            value=str(len(state.open_symbols)),
            threshold="2",
        )
    if state.open_symbols.count(symbol) >= MAX_POSITIONS_PER_PAIR:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"1 position max sur {symbol}",
            rule="1 position par coin",
            value=str(state.open_symbols.count(symbol)),
            threshold="1",
        )
    if state.bot_cash_usdt < POSITION_SIZE_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"capital bot insuffisant ({state.bot_cash_usdt:.2f} USDT < 20)",
            rule="capital bot",
            value=f"{state.bot_cash_usdt:.2f}",
            threshold="20",
        )
    if POSITION_SIZE_USDT > BOT_CAPITAL_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "taille de position supérieure au capital bot",
            rule="taille",
            value="20",
            threshold="100",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"risque OK : 20 USDT, {len(state.open_symbols)}/{MAX_POSITIONS} positions",
        rule="risque",
        value=str(len(state.open_symbols)),
        threshold="2",
    )


def evaluate_grok(symbol: str, state: RiskState, stake_usdt: float) -> AgentVerdict:
    """Mêmes pauses et plafonds que V3, avec une mise GROK jusqu'à 20 USDT."""
    if stake_usdt <= 0 or stake_usdt > POSITION_SIZE_USDT + 1e-12:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "mise GROK refusée : 20 USDT maximum par position",
            rule="20 USDT max",
            value=f"{stake_usdt:.4f}",
            threshold="20",
        )
    grok_state = RiskState(
        open_symbols=state.open_symbols,
        bot_cash_usdt=state.bot_cash_usdt,
        daily_pnl_net=state.daily_pnl_net,
        consecutive_losses=state.consecutive_losses,
        pause_until_ms=state.pause_until_ms,
        stopped_until_next_day=state.stopped_until_next_day,
        target_reached=state.target_reached,
        now_ms=state.now_ms,
        last_stake_usdt=POSITION_SIZE_USDT,
        requested_stake_usdt=POSITION_SIZE_USDT,
        averaging_down=False,
    )
    verdict = evaluate(symbol, grok_state)
    if not verdict.yes:
        return verdict
    if state.bot_cash_usdt + 1e-12 < stake_usdt:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"capital bot insuffisant ({state.bot_cash_usdt:.2f} USDT < {stake_usdt:.2f})",
            rule="capital bot",
            value=f"{state.bot_cash_usdt:.2f}",
            threshold=f"{stake_usdt:.2f}",
        )
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"risque OK : {stake_usdt:.2f} USDT, {len(state.open_symbols)}/{MAX_POSITIONS} positions",
        rule="risque",
        value=str(len(state.open_symbols)),
        threshold="2",
    )


def pause_after_close(
    *,
    pnl_net: float,
    daily_pnl_net: float,
    consecutive_losses: int,
    now_ms: int,
) -> tuple[int, int, bool, Optional[str]]:
    """Retourne (consecutive_losses, pause_until_ms, stopped_until_next_day, alerte)."""
    stopped = False
    pause_until = 0
    alert = None
    if pnl_net < 0:
        consecutive_losses += 1
    else:
        consecutive_losses = 0

    if daily_pnl_net <= -RISK_DAILY_LOSS_STOP_USDT:
        stopped = True
        alert = "Perte du jour -10 USDT : arrêt jusqu'au lendemain."
    elif daily_pnl_net <= -RISK_DAILY_LOSS_PAUSE_USDT:
        pause_until = now_ms + RISK_DAILY_LOSS_PAUSE_SECONDS * 1000
        alert = "Perte du jour -5 USDT : pause 60 min."
    elif consecutive_losses >= RISK_CONSECUTIVE_LOSSES:
        pause_until = now_ms + RISK_CONSECUTIVE_PAUSE_SECONDS * 1000
        alert = "2 pertes de suite : pause 15 min."
    return consecutive_losses, pause_until, stopped, alert
