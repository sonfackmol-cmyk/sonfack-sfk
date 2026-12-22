from sonfack_sfk.binance.rest import _parse_kline
from sonfack_sfk.candles import (
    closed_only,
    merge_series,
    span_ms,
    twenty_m1_span_ok,
    upsert_candle,
)
from sonfack_sfk.models import Candle
from tests.helpers import candle


def _m1(i, closed=True):
    return candle(i, 1.0, 1.01, 0.99, 1.005, 10, closed=closed)


def test_twenty_closed_m1_candles_span_twenty_minutes():
    series = [_m1(i) for i in range(20)]
    assert twenty_m1_span_ok(series) is True
    assert span_ms(series) == 20 * 60_000
    assert series[-1].close_time - series[0].open_time + 1 == 20 * 60_000


def test_unclosed_candle_is_not_counted():
    series = [_m1(i) for i in range(19)]
    series.append(_m1(19, closed=False))
    assert len(closed_only(series)) == 19
    assert twenty_m1_span_ok(series) is False


def test_reconnect_and_rest_ws_overlap_do_not_double_count():
    series = [_m1(i) for i in range(20)]
    # Même bougie revue après reconnexion WS.
    assert upsert_candle(series, _m1(19)) is False
    assert len(series) == 20
    # REST avait déjà la série ; le WS renvoie les mêmes open_time.
    merged = merge_series(series, [_m1(i) for i in range(20)])
    assert len(merged) == 20
    assert [c.open_time for c in merged] == [c.open_time for c in series]
    assert twenty_m1_span_ok(merged) is True
    # Une bougie ouverte puis clôturée reste une seule bougie.
    forming = [_m1(i) for i in range(19)]
    upsert_candle(forming, _m1(19, closed=False))
    assert upsert_candle(forming, _m1(19, closed=True)) is True
    assert len(forming) == 20
    assert twenty_m1_span_ok(forming) is True


def test_rest_kline_is_closed_only_after_close_time():
    open_time = 1_700_000_000_000
    row = [open_time, "1", "1.1", "0.9", "1.05", "10", open_time + 59_999, "10"]
    still_open = _parse_kline(row, at_ms=open_time + 30_000)
    closed = _parse_kline(row, at_ms=open_time + 60_000)
    assert still_open.closed is False
    assert closed.closed is True


def test_stale_open_update_does_not_reopen_a_closed_candle():
    series = [_m1(0)]
    assert upsert_candle(series, _m1(0, closed=False)) is False
    assert series[0].closed is True
    assert isinstance(series[0], Candle)
