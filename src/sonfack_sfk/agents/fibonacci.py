"""Agent 5 — FIBONACCI V3.

Seul à toucher à Fibonacci. H depuis la bougie signal, confirmé par 2 bougies,
L = plus bas des 20 bougies avant H, zone 38,2–61,8 %, puis ENTRÉE.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from sonfack_sfk.config import (
    FIB_CONFIRM_CANDLES,
    FIB_ENTRY_WINDOW,
    FIB_H_WINDOW,
    FIB_LEVEL_382,
    FIB_LEVEL_500,
    FIB_LEVEL_618,
    FIB_LEVEL_786,
    FIB_LOOKBACK,
    FIB_MIN_IMPULSE_PCT,
)
from sonfack_sfk.models import AgentVerdict, Candle, Signal


AGENT_NAME = "FIBONACCI"


@dataclass
class FibSetup:
    low: Optional[float] = None
    high: Optional[float] = None
    high_index: Optional[int] = None
    confirmed: bool = False
    impulse_ok: bool = False
    pullback_seen: bool = False
    cancelled: bool = False
    expired: bool = False
    reason: str = ""
    rule: str = ""
    value: str = ""
    threshold: str = ""
    zone: str = "V3"
    zone_low: Optional[float] = None
    zone_high: Optional[float] = None
    level_382: Optional[float] = None
    level_500: Optional[float] = None
    level_618: Optional[float] = None
    level_786: Optional[float] = None
    entry_close: Optional[float] = None

    def as_dict(self) -> dict:
        return {
            "L": self.low,
            "H": self.high,
            "confirmed": self.confirmed,
            "impulse_ok": self.impulse_ok,
            "pullback_seen": self.pullback_seen,
            "cancelled": self.cancelled,
            "expired": self.expired,
            "reason": self.reason,
            "rule": self.rule,
            "value": self.value,
            "threshold": self.threshold,
            "zone": self.zone,
            "zone_low": self.zone_low,
            "zone_high": self.zone_high,
            "38.2": self.level_382,
            "50": self.level_500,
            "61.8": self.level_618,
            "78.6": self.level_786,
            "entry_close": self.entry_close,
        }


def fib_levels(high: float, low: float) -> dict[str, float]:
    span = high - low
    return {
        "38.2": high - FIB_LEVEL_382 * span,
        "50": high - FIB_LEVEL_500 * span,
        "61.8": high - FIB_LEVEL_618 * span,
        "78.6": high - FIB_LEVEL_786 * span,
    }


def zone_bounds(levels: dict[str, float]) -> tuple[float, float]:
    """Zone V3 unique : 38,2 % à 61,8 %."""
    bottom = levels["61.8"]
    top = levels["38.2"]
    return min(bottom, top), max(bottom, top)


def _closed(candles_m1: Sequence[Candle]) -> list[Candle]:
    return [c for c in candles_m1 if c.closed]


def _signal_index(signal: Signal, closed: Sequence[Candle]) -> Optional[int]:
    for i, candle in enumerate(closed):
        if candle.open_time == signal.candle.open_time:
            return i
    return None


def _refuse(setup: FibSetup, reason: str, rule: str, value: str = "", threshold: str = "") -> FibSetup:
    setup.reason = reason
    setup.rule = rule
    setup.value = value
    setup.threshold = threshold
    return setup


def compute_fib(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> FibSetup:
    """H = plus haut depuis la bougie signal, incluse. L = plus bas des 20 bougies avant H."""
    closed = _closed(candles_m1)
    signal_idx = _signal_index(signal, closed)
    setup = FibSetup(reason=f"{signal.symbol}: Fibonacci en attente du sommet")
    if signal_idx is None or signal_idx < FIB_LOOKBACK:
        return _refuse(
            setup,
            f"{signal.symbol}: historique insuffisant pour Fibonacci",
            "historique",
            str(0 if signal_idx is None else signal_idx),
            str(FIB_LOOKBACK),
        )

    high_index = signal_idx
    high = closed[signal_idx].high
    # H compte depuis la bougie signal, incluse. Un nouveau sommet recommence le compte.
    for i in range(signal_idx + 1, len(closed)):
        if closed[i].high > high:
            high = closed[i].high
            high_index = i

    candles_after_signal = len(closed) - signal_idx - 1
    confirmed = False
    if high_index + FIB_CONFIRM_CANDLES < len(closed):
        window = closed[high_index + 1 : high_index + 1 + FIB_CONFIRM_CANDLES]
        confirmed = len(window) == FIB_CONFIRM_CANDLES and all(c.high <= high for c in window)

    setup.high = high
    setup.high_index = high_index

    if not confirmed and candles_after_signal >= FIB_H_WINDOW:
        setup.cancelled = True
        return _refuse(
            setup,
            f"{signal.symbol}: pas de H confirmé 20 bougies après le signal",
            "H non confirmé",
            str(candles_after_signal),
            str(FIB_H_WINDOW),
        )

    if high_index < FIB_LOOKBACK:
        return _refuse(
            setup,
            f"{signal.symbol}: pas 20 bougies avant le sommet",
            "historique",
            str(high_index),
            str(FIB_LOOKBACK),
        )

    before = closed[high_index - FIB_LOOKBACK : high_index]
    low = min(c.low for c in before)
    levels = fib_levels(high, low)
    zone_low, zone_high = zone_bounds(levels)
    setup.low = low
    setup.level_382 = levels["38.2"]
    setup.level_500 = levels["50"]
    setup.level_618 = levels["61.8"]
    setup.level_786 = levels["78.6"]
    setup.zone_low = zone_low
    setup.zone_high = zone_high
    setup.confirmed = confirmed
    impulse = (high - low) / low if low > 0 else 0.0
    setup.impulse_ok = impulse + 1e-15 >= FIB_MIN_IMPULSE_PCT / 100.0

    after_high = closed[high_index + 1 :]
    # Annulation : prix sous 78,6 %. Le prix live et le bas des bougies après H comptent.
    prices_after = [candle.low for candle in after_high]
    if live_price is not None:
        prices_after.append(live_price)
    if setup.level_786 is not None and any(price < setup.level_786 for price in prices_after):
        worst = min(prices_after)
        setup.cancelled = True
        return _refuse(
            setup,
            f"{signal.symbol}: prix sous 78,6 % ({setup.level_786:.8f})",
            "prix sous 78,6 %",
            f"{worst:.8f}",
            f"{setup.level_786:.8f}",
        )

    # Zone : le bas d'une bougie après H doit atteindre le niveau 38,2 % ou plus bas.
    if confirmed and setup.level_382 is not None:
        if any(candle.low <= setup.level_382 + 1e-15 for candle in after_high):
            setup.pullback_seen = True

    if len(after_high) > FIB_ENTRY_WINDOW:
        setup.expired = True
        return _refuse(
            setup,
            f"{signal.symbol}: pas d'entrée 20 bougies après H",
            "pas d'entrée 20 bougies après H",
            str(len(after_high)),
            str(FIB_ENTRY_WINDOW),
        )

    if not setup.confirmed:
        return _refuse(
            setup,
            f"{signal.symbol}: sommet {high:.8f} pas encore confirmé par 2 bougies",
            "ATTENTE H",
            str(max(0, len(closed) - high_index - 1)),
            str(FIB_CONFIRM_CANDLES),
        )
    if not setup.impulse_ok:
        return _refuse(
            setup,
            f"{signal.symbol}: impulsion {(impulse * 100):.2f} % < 2 %",
            "impulsion",
            f"{impulse * 100:.2f}",
            f"{FIB_MIN_IMPULSE_PCT:.0f}",
        )
    if not setup.pullback_seen:
        low_after = min((candle.low for candle in after_high), default=None)
        return _refuse(
            setup,
            (
                f"{signal.symbol}: le bas d'une bougie après H n'a pas atteint "
                f"le niveau 38,2 % ({setup.level_382:.8f})"
            ),
            "zone 38,2 %",
            "" if low_after is None else f"{low_after:.8f}",
            f"{setup.level_382:.8f}",
        )
    setup.reason = f"{signal.symbol}: zone 38,2–61,8 % touchée, attente de la bougie d'entrée"
    setup.rule = "ATTENTE REPLI"
    return setup


def _check_entry(
    signal: Signal,
    closed: Sequence[Candle],
    live_price: Optional[float] = None,
) -> tuple[Optional[AgentVerdict], FibSetup]:
    setup = compute_fib(signal, closed, live_price=live_price)
    if setup.cancelled or setup.expired or not setup.confirmed or not setup.impulse_ok or not setup.pullback_seen:
        return None, setup
    if len(closed) < 2 or setup.level_618 is None or setup.high is None or setup.high_index is None:
        return None, setup
    candle = closed[-1]
    previous = closed[-2]
    entry_index = len(closed) - 1
    if entry_index <= setup.high_index:
        return None, setup
    if entry_index - setup.high_index > FIB_ENTRY_WINDOW:
        return None, setup
    if (
        candle.is_green
        and candle.close > previous.high
        and candle.close + 1e-15 >= setup.level_618
        and candle.close < setup.high
    ):
        setup.entry_close = candle.close
        verdict = AgentVerdict(
            AGENT_NAME,
            True,
            (
                f"{signal.symbol}: ENTRÉE, verte au-dessus du haut précédent, "
                f"clôture >= 61,8 % ({setup.level_618:.8f}) et sous H ({setup.high:.8f})"
            ),
            rule="ENTRÉE",
            value=f"{candle.close:.8f}",
            threshold=f"{setup.level_618:.8f}",
        )
        return verdict, setup
    setup.reason = f"{signal.symbol}: bougie d'entrée non conforme"
    setup.rule = "ENTRÉE"
    setup.value = f"{candle.close:.8f}"
    setup.threshold = f">= {setup.level_618:.8f} et < {setup.high:.8f}"
    return None, setup


def tracking_done(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> bool:
    fib = compute_fib(signal, candles_m1, live_price=live_price)
    return fib.cancelled or fib.expired


def evaluate(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> AgentVerdict:
    if signal.bought:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{signal.symbol}: un seul achat par signal",
            rule="un seul achat",
            value="acheté",
            threshold="1",
        )

    closed = _closed(candles_m1)
    if not closed:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: pas de bougie M1", rule="bougie clôturée")

    signal_idx = _signal_index(signal, closed)
    if signal_idx is None:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: bougie signal introuvable", rule="signal")

    if len(closed) - signal_idx - 1 == 0:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{signal.symbol}: en attente d'une bougie M1 après le signal",
            rule="ATTENTE H",
            value="0",
            threshold="2",
        )

    entry, fib = _check_entry(signal, closed, live_price=live_price)
    if entry is not None:
        return entry
    return AgentVerdict(
        AGENT_NAME,
        False,
        fib.reason or f"{signal.symbol}: pas d'entrée Fibonacci",
        rule=fib.rule,
        value=fib.value,
        threshold=fib.threshold,
    )
