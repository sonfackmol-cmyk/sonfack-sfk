"""Agent 5 — SNIPER.

Seul responsable des entrées et de Fibonacci.
La stratégie Fibonacci est toujours active et calculée sur chaque coin signalé.

Live par défaut : setup C uniquement. Les setups A et B restent dans le code,
désactivés par config. Si on les réactive, priorité C puis A puis B.
Un seul achat par signal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from sonfack_sfk import config
from sonfack_sfk.config import (
    FIB_CONFIRM_CANDLES,
    FIB_ENTRY_WINDOW,
    FIB_LEVEL_382,
    FIB_LEVEL_500,
    FIB_LEVEL_618,
    FIB_LEVEL_786,
    FIB_LOOKBACK,
    FIB_MIN_IMPULSE_PCT,
    SNIPER_BREAKOUT_LOOKBACK,
    SNIPER_EMA_FAST,
    SNIPER_EMA_SLOW,
    SNIPER_RETEST_TOLERANCE_PCT,
    SNIPER_RSI_MAX,
    SNIPER_RSI_MIN,
    SNIPER_RSI_PERIOD,
    SNIPER_WINDOW_CANDLES,
)
from sonfack_sfk.indicators import ema, rsi
from sonfack_sfk.models import AgentVerdict, Candle, Signal


AGENT_NAME = "SNIPER"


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
    level_382: Optional[float] = None
    level_500: Optional[float] = None
    level_618: Optional[float] = None
    level_786: Optional[float] = None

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
            "38.2": self.level_382,
            "50": self.level_500,
            "61.8": self.level_618,
            "78.6": self.level_786,
        }


def breakout_level(candles_m1: Sequence[Candle], signal_index: int) -> Optional[float]:
    """N = plus haut des 20 bougies précédant la bougie signal."""
    if signal_index < SNIPER_BREAKOUT_LOOKBACK:
        return None
    window = candles_m1[signal_index - SNIPER_BREAKOUT_LOOKBACK : signal_index]
    if len(window) < SNIPER_BREAKOUT_LOOKBACK:
        return None
    return max(c.high for c in window)


def fib_levels(high: float, low: float) -> dict[str, float]:
    span = high - low
    return {
        "38.2": high - FIB_LEVEL_382 * span,
        "50": high - FIB_LEVEL_500 * span,
        "61.8": high - FIB_LEVEL_618 * span,
        "78.6": high - FIB_LEVEL_786 * span,
    }


def _touches_level(candle: Candle, level: float) -> bool:
    tol = SNIPER_RETEST_TOLERANCE_PCT / 100.0
    low_band = level * (1.0 - tol)
    high_band = level * (1.0 + tol)
    return candle.low <= high_band and candle.high >= low_band


def _touches_ema(candle: Candle, ema_value: float) -> bool:
    """Le prix touche l'EMA21 seulement si l'EMA est dans l'intervalle de la bougie."""
    return candle.low <= ema_value <= candle.high


def _closed(candles_m1: Sequence[Candle]) -> list[Candle]:
    return [c for c in candles_m1 if c.closed]


def _signal_index(signal: Signal, closed: Sequence[Candle]) -> Optional[int]:
    for i, candle in enumerate(closed):
        if candle.open_time == signal.candle.open_time:
            return i
    return None


def compute_fib(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> FibSetup:
    """Calcule L, H et les niveaux. Recalcule si un nouveau sommet arrive avant le repli."""
    closed = _closed(candles_m1)
    signal_idx = _signal_index(signal, closed)
    setup = FibSetup(reason=f"{signal.symbol}: Fibonacci en attente du sommet")
    if signal_idx is None or signal_idx < FIB_LOOKBACK:
        setup.reason = f"{signal.symbol}: historique insuffisant pour Fibonacci"
        return setup

    # Parcours depuis le signal. Un nouveau sommet avant le repli recalcule L, H et les niveaux.
    high_index = signal_idx
    high = closed[signal_idx].high
    pullback_seen = False
    confirmed = False
    for i in range(signal_idx + 1, len(closed)):
        candle = closed[i]
        if (not pullback_seen) and candle.high > high:
            high = candle.high
            high_index = i
            confirmed = False
            continue
        after = i - high_index
        if after >= FIB_CONFIRM_CANDLES:
            window = closed[high_index + 1 : high_index + 1 + FIB_CONFIRM_CANDLES]
            confirmed = len(window) == FIB_CONFIRM_CANDLES and all(c.high <= high for c in window)
        if confirmed and high_index >= FIB_LOOKBACK:
            low_i = min(c.low for c in closed[high_index - FIB_LOOKBACK : high_index])
            levels_i = fib_levels(high, low_i)
            zone_low = min(levels_i["61.8"], levels_i["38.2"])
            zone_high = max(levels_i["61.8"], levels_i["38.2"])
            # Le repli se constate à partir de la 2e bougie de confirmation.
            if after >= FIB_CONFIRM_CANDLES and candle.low <= zone_high and candle.high >= zone_low:
                pullback_seen = True

    if high_index < FIB_LOOKBACK:
        setup.reason = f"{signal.symbol}: pas 20 bougies avant le sommet"
        return setup

    before = closed[high_index - FIB_LOOKBACK : high_index]
    low = min(c.low for c in before)
    levels = fib_levels(high, low)
    setup.low = low
    setup.high = high
    setup.high_index = high_index
    setup.level_382 = levels["38.2"]
    setup.level_500 = levels["50"]
    setup.level_618 = levels["61.8"]
    setup.level_786 = levels["78.6"]
    setup.confirmed = confirmed
    impulse = (high - low) / low if low > 0 else 0.0
    setup.impulse_ok = impulse + 1e-15 >= FIB_MIN_IMPULSE_PCT / 100.0

    after_high = closed[high_index + 1 :]
    prices_after = [candle.low for candle in after_high]
    if live_price is not None:
        prices_after.append(live_price)
    if any(price < setup.level_786 for price in prices_after):
        setup.cancelled = True
        setup.reason = f"{signal.symbol}: prix sous 78,6 % ({setup.level_786:.8f})"
        return setup

    zone_low = min(setup.level_618, setup.level_382)
    zone_high = max(setup.level_618, setup.level_382)
    if setup.confirmed and live_price is not None and zone_low <= live_price <= zone_high:
        pullback_seen = True
    setup.pullback_seen = pullback_seen

    if len(after_high) > FIB_ENTRY_WINDOW:
        setup.expired = True
        setup.reason = f"{signal.symbol}: 10 bougies après H sans entrée"
        return setup

    if not setup.confirmed:
        setup.reason = f"{signal.symbol}: sommet {high:.8f} pas encore confirmé par 2 bougies"
        return setup
    if not setup.impulse_ok:
        setup.reason = f"{signal.symbol}: impulsion {(impulse * 100):.2f} % < 2 %"
        return setup
    if not setup.pullback_seen:
        setup.reason = (
            f"{signal.symbol}: attente du repli dans la zone "
            f"{setup.level_382:.8f}–{setup.level_618:.8f}"
        )
        return setup
    setup.reason = f"{signal.symbol}: zone Fibonacci atteinte, attente de la bougie d'entrée"
    return setup


def _check_fib_entry(
    signal: Signal,
    closed: Sequence[Candle],
    live_price: Optional[float] = None,
) -> tuple[Optional[AgentVerdict], FibSetup]:
    setup = compute_fib(signal, closed, live_price=live_price)
    if setup.cancelled or setup.expired or not setup.confirmed or not setup.impulse_ok or not setup.pullback_seen:
        return None, setup
    if len(closed) < 2 or setup.level_618 is None or setup.high_index is None:
        return None, setup
    candle = closed[-1]
    previous = closed[-2]
    # La bougie d'entrée doit être après le sommet, et dans les 10 bougies après H.
    entry_index = len(closed) - 1
    if entry_index <= setup.high_index:
        return None, setup
    if entry_index - setup.high_index > FIB_ENTRY_WINDOW:
        return None, setup
    if (
        candle.is_green
        and candle.close > previous.high
        and candle.close + 1e-15 >= setup.level_618
    ):
        verdict = AgentVerdict(
            AGENT_NAME,
            True,
            (
                f"{signal.symbol}: Fibonacci C, verte au-dessus du haut précédent, "
                f"clôture >= 61,8 % ({setup.level_618:.8f})"
            ),
            setup="C",
        )
        return verdict, setup
    return None, setup


def tracking_done(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> bool:
    """Le signal est terminé quand C est annulé ou expiré.

    Si A ou B sont réactivés, il faut aussi avoir dépassé leur fenêtre de 10 bougies.
    """
    closed = _closed(candles_m1)
    signal_idx = _signal_index(signal, closed)
    if signal_idx is None:
        return False
    after = len(closed) - signal_idx - 1
    fib = compute_fib(signal, closed, live_price=live_price)
    c_done = (not config.SNIPER_SETUP_C_ENABLED) or fib.cancelled or fib.expired
    ab_enabled = config.SNIPER_SETUP_A_ENABLED or config.SNIPER_SETUP_B_ENABLED
    if ab_enabled:
        return after > SNIPER_WINDOW_CANDLES and c_done
    return c_done


def evaluate(
    signal: Signal,
    candles_m1: Sequence[Candle],
    live_price: Optional[float] = None,
) -> AgentVerdict:
    if signal.bought:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: un seul achat par signal")

    closed = _closed(candles_m1)
    if not closed:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: pas de bougie M1")

    signal_idx = _signal_index(signal, closed)
    if signal_idx is None:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: bougie signal introuvable")

    after = closed[signal_idx + 1 :]
    waited = len(after)
    if waited == 0:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{signal.symbol}: en attente d'une bougie M1 après le signal",
        )

    # C d'abord, s'il est actif, même au-delà de la fenêtre A/B.
    fib = compute_fib(signal, closed, live_price=live_price)
    if config.SNIPER_SETUP_C_ENABLED:
        pattern_c, fib = _check_fib_entry(signal, closed, live_price=live_price)
        if pattern_c is not None:
            return pattern_c

    if waited <= SNIPER_WINDOW_CANDLES:
        if config.SNIPER_SETUP_A_ENABLED:
            pattern_a = _check_breakout_retest(signal, closed, signal_idx, after)
            if pattern_a is not None:
                return pattern_a
        if config.SNIPER_SETUP_B_ENABLED:
            pattern_b = _check_pullback(signal, closed, signal_idx, after)
            if pattern_b is not None:
                return pattern_b

    ab_enabled = config.SNIPER_SETUP_A_ENABLED or config.SNIPER_SETUP_B_ENABLED
    if ab_enabled and waited > SNIPER_WINDOW_CANDLES and (fib.cancelled or fib.expired or not config.SNIPER_SETUP_C_ENABLED):
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{signal.symbol}: fenêtre de 10 bougies M1 dépassée",
        )
    if config.SNIPER_SETUP_C_ENABLED:
        detail = fib.reason or f"{signal.symbol}: aucun setup C"
    else:
        detail = f"{signal.symbol}: aucun setup A ou B"
    return AgentVerdict(AGENT_NAME, False, detail)


def _check_breakout_retest(
    signal: Signal,
    closed: Sequence[Candle],
    signal_idx: int,
    after: Sequence[Candle],
) -> Optional[AgentVerdict]:
    n_level = signal.breakout_level
    if n_level is None:
        n_level = breakout_level(closed, signal_idx)
    if n_level is None:
        return None
    if signal.candle.close <= n_level:
        return None

    retest_seen = False
    for candle in after:
        if not retest_seen and _touches_level(candle, n_level):
            retest_seen = True
            if candle.is_green and candle.close > n_level:
                return AgentVerdict(
                    AGENT_NAME,
                    True,
                    f"{signal.symbol}: cassure-retest, clôture verte au-dessus de N {n_level:.8f}",
                    setup="A",
                )
            continue
        if retest_seen and candle.is_green and candle.close > n_level:
            return AgentVerdict(
                AGENT_NAME,
                True,
                f"{signal.symbol}: cassure-retest, clôture verte au-dessus de N {n_level:.8f}",
                setup="A",
            )
    return None


def _check_pullback(
    signal: Signal,
    closed: Sequence[Candle],
    signal_idx: int,
    after: Sequence[Candle],
) -> Optional[AgentVerdict]:
    touch_seen = False
    for offset, candle in enumerate(after):
        idx = signal_idx + 1 + offset
        series = closed[: idx + 1]
        closes = [c.close for c in series]
        ema21 = ema(closes, SNIPER_EMA_SLOW)
        ema9 = ema(closes, SNIPER_EMA_FAST)
        rsi14 = rsi(closes, SNIPER_RSI_PERIOD)
        if ema21 is None or ema9 is None or rsi14 is None:
            continue
        if not touch_seen and _touches_ema(candle, ema21):
            touch_seen = True
            if (
                candle.is_green
                and candle.close > ema9
                and SNIPER_RSI_MIN <= rsi14 <= SNIPER_RSI_MAX
            ):
                return AgentVerdict(
                    AGENT_NAME,
                    True,
                    f"{signal.symbol}: repli EMA21, verte au-dessus EMA9, RSI14 {rsi14:.1f}",
                    setup="B",
                )
            continue
        if (
            touch_seen
            and candle.is_green
            and candle.close > ema9
            and SNIPER_RSI_MIN <= rsi14 <= SNIPER_RSI_MAX
        ):
            return AgentVerdict(
                AGENT_NAME,
                True,
                f"{signal.symbol}: repli EMA21, verte au-dessus EMA9, RSI14 {rsi14:.1f}",
                setup="B",
            )
    return None
