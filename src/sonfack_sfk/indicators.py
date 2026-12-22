"""Indicateurs : EMA et RSI (Wilder). Aucune IA."""

from __future__ import annotations

from typing import Optional, Sequence


def sma(values: Sequence[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period:
        return None
    window = values[-period:]
    return sum(window) / period


def ema(values: Sequence[float], period: int) -> Optional[float]:
    """EMA classique : amorce SMA, puis lissage 2/(period+1)."""
    series = ema_series(values, period)
    if not series:
        return None
    return series[-1]


def ema_series(values: Sequence[float], period: int) -> list[float]:
    if period <= 0 or len(values) < period:
        return []
    k = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out = [seed]
    prev = seed
    for price in values[period:]:
        prev = price * k + prev * (1.0 - k)
        out.append(prev)
    return out


def rsi(values: Sequence[float], period: int = 14) -> Optional[float]:
    """RSI de Wilder."""
    series = rsi_series(values, period)
    if not series:
        return None
    return series[-1]


def rsi_series(values: Sequence[float], period: int = 14) -> list[float]:
    if period <= 0 or len(values) < period + 1:
        return []
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        if delta >= 0:
            gains += delta
        else:
            losses -= delta
    avg_gain = gains / period
    avg_loss = losses / period
    out: list[float] = [_rsi_from_avgs(avg_gain, avg_loss)]
    for i in range(period + 1, len(values)):
        delta = values[i] - values[i - 1]
        gain = delta if delta > 0 else 0.0
        loss = -delta if delta < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out.append(_rsi_from_avgs(avg_gain, avg_loss))
    return out


def _rsi_from_avgs(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def pct_change(new: float, old: float) -> Optional[float]:
    if old == 0:
        return None
    return (new / old - 1.0) * 100.0
