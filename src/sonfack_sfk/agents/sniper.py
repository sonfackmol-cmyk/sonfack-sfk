"""Agent 5 — SNIPER.

Dans les 10 bougies M1 après le signal :
A) cassure-retest : la bougie signal clôture au-dessus du plus haut des 20
   précédentes (N), le prix revient à N +/- 0,2 %, puis une bougie verte
   clôture au-dessus de N ;
B) repli : le prix touche l'EMA21, puis une bougie verte clôture au-dessus
   de l'EMA9 avec RSI14 entre 45 et 70.
"""

from __future__ import annotations

from typing import Optional, Sequence

from sonfack_sfk.config import (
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


def breakout_level(candles_m1: Sequence[Candle], signal_index: int) -> Optional[float]:
    """N = plus haut des 20 bougies précédant la bougie signal."""
    if signal_index < SNIPER_BREAKOUT_LOOKBACK:
        return None
    window = candles_m1[signal_index - SNIPER_BREAKOUT_LOOKBACK : signal_index]
    if len(window) < SNIPER_BREAKOUT_LOOKBACK:
        return None
    return max(c.high for c in window)


def _touches_level(candle: Candle, level: float) -> bool:
    tol = SNIPER_RETEST_TOLERANCE_PCT / 100.0
    low_band = level * (1.0 - tol)
    high_band = level * (1.0 + tol)
    return candle.low <= high_band and candle.high >= low_band


def _touches_ema(candle: Candle, ema_value: float) -> bool:
    """Le prix touche l'EMA21 seulement si l'EMA est dans l'intervalle de la bougie."""
    return candle.low <= ema_value <= candle.high


def evaluate(
    signal: Signal,
    candles_m1: Sequence[Candle],
) -> AgentVerdict:
    closed = [c for c in candles_m1 if c.closed]
    if not closed:
        return AgentVerdict(AGENT_NAME, False, f"{signal.symbol}: pas de bougie M1")

    # Index de la bougie signal dans la série clôturée
    signal_idx = None
    for i, candle in enumerate(closed):
        if candle.open_time == signal.candle.open_time:
            signal_idx = i
            break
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
    if waited > SNIPER_WINDOW_CANDLES:
        return AgentVerdict(
            AGENT_NAME,
            False,
            f"{signal.symbol}: fenêtre de 10 bougies M1 dépassée",
        )

    pattern_a = _check_breakout_retest(signal, closed, signal_idx, after)
    if pattern_a is not None:
        return pattern_a
    pattern_b = _check_pullback(signal, closed, signal_idx, after)
    if pattern_b is not None:
        return pattern_b
    return AgentVerdict(
        AGENT_NAME,
        False,
        f"{signal.symbol}: ni cassure-retest ni repli dans les {waited}/10 bougies",
    )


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
            # La même bougie peut retester puis clôturer verte au-dessus de N
            if candle.is_green and candle.close > n_level:
                return AgentVerdict(
                    AGENT_NAME,
                    True,
                    f"{signal.symbol}: cassure-retest, clôture verte au-dessus de N {n_level:.8f}",
                )
            continue
        if retest_seen and candle.is_green and candle.close > n_level:
            return AgentVerdict(
                AGENT_NAME,
                True,
                f"{signal.symbol}: cassure-retest, clôture verte au-dessus de N {n_level:.8f}",
            )
    return None


def _check_pullback(
    signal: Signal,
    closed: Sequence[Candle],
    signal_idx: int,
    after: Sequence[Candle],
) -> Optional[AgentVerdict]:
    touch_seen = False
    # On recalcule EMA/RSI à chaque bougie après le signal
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
            # La bougie de touche peut aussi être la bougie de reprise
            if (
                candle.is_green
                and candle.close > ema9
                and SNIPER_RSI_MIN <= rsi14 <= SNIPER_RSI_MAX
            ):
                return AgentVerdict(
                    AGENT_NAME,
                    True,
                    f"{signal.symbol}: repli EMA21, verte au-dessus EMA9, RSI14 {rsi14:.1f}",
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
            )
    return None
