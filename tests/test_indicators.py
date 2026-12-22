from sonfack_sfk.indicators import ema, ema_series, rsi, rsi_series, sma


def test_sma():
    assert sma([1, 2, 3, 4], 2) == 3.5
    assert sma([1], 2) is None


def test_ema_seed_is_sma_then_smooths():
    values = [1, 2, 3, 4, 5, 6]
    series = ema_series(values, 3)
    assert series[0] == 2.0  # SMA des 3 premiers
    k = 2 / 4
    expected = 4 * k + 2.0 * (1 - k)
    assert abs(series[1] - expected) < 1e-12
    assert ema(values, 3) == series[-1]


def test_ema_needs_period():
    assert ema([1, 2], 3) is None


def test_rsi_all_gains_is_100():
    values = list(range(1, 30))
    assert rsi(values, 14) == 100.0


def test_rsi_bounds_and_length():
    values = [10, 11, 10.5, 10.8, 11.2, 11.0, 10.7, 10.9, 11.3, 11.1, 10.6, 10.4, 10.8, 11.0, 11.4, 11.2]
    series = rsi_series(values, 14)
    assert len(series) == len(values) - 14
    assert all(0.0 <= x <= 100.0 for x in series)
    assert rsi(values, 14) == series[-1]
