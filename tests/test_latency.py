import time

from sonfack_sfk.agents.scout import evaluate as scout
from sonfack_sfk.agents.sniper import evaluate as sniper
from sonfack_sfk.models import Signal
from tests.helpers import candle, flat_series
from tests.test_agents import test_sniper_breakout_retest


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
