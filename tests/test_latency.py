import time

from sonfack_sfk.agents.fibonacci import evaluate as fibonacci
from sonfack_sfk.agents.scout import evaluate as scout
from tests.helpers import candle, flat_series
from tests.test_fibonacci import _series, _sig


def test_decision_under_200ms():
    candles = flat_series(40, volume=100)
    candles[-1] = candle(39, 1.0, 1.1, 0.99, 1.05, 400)
    t0 = time.perf_counter()
    for _ in range(30):
        scout("PEPEUSDT", candles)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # 30 paires en parallèle logique : le budget est par décision après clôture
    per = elapsed_ms / 30.0
    assert per < 200.0
    series = _series()
    t1 = time.perf_counter()
    fibonacci(_sig(series), series)
    assert (time.perf_counter() - t1) * 1000.0 < 200.0
