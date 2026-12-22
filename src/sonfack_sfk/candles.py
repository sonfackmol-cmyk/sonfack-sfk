"""Bougies : une bougie compte seulement une fois clôturée, sans doublon."""

from __future__ import annotations

import time
from typing import Optional, Sequence

from sonfack_sfk.models import Candle

M1_MS = 60_000
SERIES_LIMIT = 300


def now_ms() -> int:
    return int(time.time() * 1000)


def normalize_epoch_ms(value: int) -> int:
    """Les archives data.binance.vision peuvent être en microsecondes."""
    stamp = int(value)
    if stamp > 10**14:
        return stamp // 1000
    return stamp


def rest_kline_closed(close_time: int, at_ms: Optional[int] = None) -> bool:
    """Une kline REST est clôturée seulement si son close_time est déjà passé.

    Binance n'envoie pas k.x sur REST. La dernière ligne est souvent encore ouverte.
    """
    close_ms = normalize_epoch_ms(close_time)
    current = now_ms() if at_ms is None else at_ms
    return close_ms < current


def closed_only(series: Sequence[Candle]) -> list[Candle]:
    return [candle for candle in series if candle.closed]


def upsert_candle(series: list[Candle], candle: Candle, limit: int = SERIES_LIMIT) -> bool:
    """Insère ou remplace par open_time. Retourne True si cette mise à jour clôture la bougie.

    Un événement non clôturé ne rouvre pas une bougie déjà clôturée.
    Le même open_time n'est jamais compté deux fois (reconnexion, REST puis WS).
    """
    for index, existing in enumerate(series):
        if existing.open_time != candle.open_time:
            continue
        if existing.closed and not candle.closed:
            return False
        newly_closed = bool(candle.closed and not existing.closed)
        series[index] = candle
        return newly_closed
    series.append(candle)
    series.sort(key=lambda item: item.open_time)
    if len(series) > limit:
        del series[:-limit]
    return bool(candle.closed)


def merge_series(existing: Sequence[Candle], incoming: Sequence[Candle], limit: int = SERIES_LIMIT) -> list[Candle]:
    """Fusionne REST et WS par open_time, sans doublon."""
    merged = list(existing)
    for candle in incoming:
        upsert_candle(merged, candle, limit=limit)
    return merged


def span_ms(closed: Sequence[Candle]) -> Optional[int]:
    """Durée couverte par des bougies clôturées : de l'ouverture de la première à la clôture de la dernière."""
    rows = closed_only(closed)
    if not rows:
        return None
    first = rows[0]
    last = rows[-1]
    return (last.close_time - first.open_time) + 1


def twenty_m1_span_ok(closed: Sequence[Candle]) -> bool:
    """20 bougies M1 clôturées consécutives durent 20 minutes."""
    rows = closed_only(closed)
    if len(rows) < 20:
        return False
    window = rows[-20:]
    for previous, current in zip(window, window[1:]):
        if current.open_time - previous.open_time != M1_MS:
            return False
        if current.open_time != previous.close_time + 1 and current.open_time != previous.open_time + M1_MS:
            return False
    return span_ms(window) == 20 * M1_MS
