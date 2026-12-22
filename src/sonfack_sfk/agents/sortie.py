"""Agent 7 — SORTIE.

Dès l'achat, OCO avec TP +2,7 % et SL -1,5 %. À +1,5 %, SL remonté à +0,3 %.
Après 15 min, vente au marché. Si la pose du SL échoue, vente immédiate.
Gère les exécutions partielles.

Seul l'agent 7 vend.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from sonfack_sfk.config import (
    EXIT_MAX_HOLD_SECONDS,
    EXIT_SL_PCT,
    EXIT_TP_PCT,
    EXIT_TRAIL_SL_PCT,
    EXIT_TRAIL_TRIGGER_PCT,
)
from sonfack_sfk.models import AgentVerdict, Position


AGENT_NAME = "SORTIE"


@dataclass
class ExitPlan:
    action: str  # HOLD | PLACE_OCO | MOVE_SL | MARKET_SELL | EMERGENCY_SELL
    reason: str
    tp_price: Optional[float] = None
    sl_price: Optional[float] = None
    qty: Optional[float] = None


def tp_price(entry: float) -> float:
    return entry * (1.0 + EXIT_TP_PCT / 100.0)


def sl_price(entry: float) -> float:
    return entry * (1.0 - EXIT_SL_PCT / 100.0)


def trailed_sl_price(entry: float) -> float:
    return entry * (1.0 + EXIT_TRAIL_SL_PCT / 100.0)


def evaluate(position: Position, last_price: float, now_ms: int, sl_ok: bool = True) -> AgentVerdict:
    plan = plan_exit(position, last_price, now_ms, sl_ok=sl_ok)
    yes = plan.action != "HOLD"
    return AgentVerdict(AGENT_NAME, yes, plan.reason)


def plan_exit(position: Position, last_price: float, now_ms: int, sl_ok: bool = True) -> ExitPlan:
    qty = position.remaining_qty if position.remaining_qty > 0 else position.qty
    if qty <= 0:
        return ExitPlan("HOLD", f"{position.symbol}: plus de quantité à vendre")

    if not sl_ok:
        return ExitPlan(
            "EMERGENCY_SELL",
            f"{position.symbol}: pose du SL échouée, vente immédiate",
            qty=qty,
        )

    held_s = (now_ms - position.opened_ms) / 1000.0
    if held_s >= EXIT_MAX_HOLD_SECONDS:
        return ExitPlan(
            "MARKET_SELL",
            f"{position.symbol}: 15 min écoulées, vente au marché",
            qty=qty,
        )

    gain_pct = 0.0
    if position.entry_price > 0 and last_price > 0:
        gain_pct = (last_price / position.entry_price - 1.0) * 100.0

    trail_price = position.entry_price * (1.0 + EXIT_TRAIL_TRIGGER_PCT / 100.0)
    if (not position.sl_moved) and last_price + 1e-12 >= trail_price:
        return ExitPlan(
            "MOVE_SL",
            f"{position.symbol}: +{gain_pct:.2f} % >= +1,5 %, SL remonté à +0,3 %",
            tp_price=tp_price(position.entry_price),
            sl_price=trailed_sl_price(position.entry_price),
            qty=qty,
        )

    if position.oco_list_id is None:
        return ExitPlan(
            "PLACE_OCO",
            f"{position.symbol}: pose OCO TP +2,7 % / SL -1,5 %",
            tp_price=tp_price(position.entry_price),
            sl_price=sl_price(position.entry_price),
            qty=qty,
        )

    return ExitPlan("HOLD", f"{position.symbol}: sortie gérée par OCO, gain {gain_pct:.2f} %")
