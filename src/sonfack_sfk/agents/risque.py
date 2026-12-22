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
        )
    if state.averaging_down:
        return AgentVerdict(AGENT_NAME, False, "moyenne à la baisse interdite")
    if state.target_reached or state.daily_pnl_net >= DAILY_TARGET_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "objectif du jour +30 USDT net atteint : plus d'achat jusqu'à 00:00 heure du Koweït",
        )
    if state.stopped_until_next_day or state.daily_pnl_net <= -RISK_DAILY_LOSS_STOP_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            "perte du jour -10 USDT : arrêt jusqu'au lendemain",
        )
    if state.now_ms < state.pause_until_ms:
        remaining = max(0, (state.pause_until_ms - state.now_ms) // 1000)
        return AgentVerdict(AGENT_NAME, False, f"pause risque encore {remaining} s")
    if state.consecutive_losses >= RISK_CONSECUTIVE_LOSSES and state.now_ms < state.pause_until_ms:
        return AgentVerdict(AGENT_NAME, False, "2 pertes de suite : pause 15 min")
    if len(state.open_symbols) >= MAX_POSITIONS:
        return AgentVerdict(AGENT_NAME, False, "2 positions max déjà ouvertes")
    if state.open_symbols.count(symbol) >= MAX_POSITIONS_PER_PAIR:
        return AgentVerdict(AGENT_NAME, False, f"1 position max sur {symbol}")
    if state.bot_cash_usdt < POSITION_SIZE_USDT:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"capital bot insuffisant ({state.bot_cash_usdt:.2f} USDT < 20)",
        )
    if POSITION_SIZE_USDT > BOT_CAPITAL_USDT:
        return AgentVerdict(AGENT_NAME, False, "taille de position supérieure au capital bot")
    return AgentVerdict(
        AGENT_NAME,
        True,
        f"risque OK : 20 USDT, {len(state.open_symbols)}/{MAX_POSITIONS} positions",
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
