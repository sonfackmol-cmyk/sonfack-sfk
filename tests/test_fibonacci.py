from sonfack_sfk.agents.fibonacci import compute_fib, evaluate as fibonacci, fib_levels, tracking_done, zone_bounds
from sonfack_sfk.models import Signal
from tests.helpers import candle


def _base_before_peak():
    # 20 bougies avant le sommet, plus bas 1,00.
    return [candle(i, 1.00, 1.01, 1.00, 1.005, 100) for i in range(20)]


def _signal():
    # Bougie signal : plus haut 1,04, pas encore le sommet final.
    return candle(20, 1.00, 1.04, 1.00, 1.03, 400)


def _peak():
    return candle(21, 1.03, 1.10, 1.03, 1.09, 200)


def _confirm():
    return [
        candle(22, 1.09, 1.09, 1.08, 1.085, 120),
        candle(23, 1.085, 1.085, 1.07, 1.075, 120),
    ]


def _pullback():
    # Le bas 1,05 atteint le niveau 38,2 % = 1,0618.
    return candle(24, 1.075, 1.075, 1.05, 1.055, 120)


def _entry():
    # Verte, clôture au-dessus du haut précédent 1,07, clôture >= 1,0382 et sous H.
    return candle(25, 1.055, 1.08, 1.05, 1.078, 140)


def _series(extra=None):
    rows = _base_before_peak() + [_signal(), _peak(), *_confirm(), _pullback(), _entry()]
    if extra:
        rows.extend(extra)
    return rows


def _sig(series):
    signal = series[20]
    return Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0)


def test_fib_numeric_example_levels():
    levels = fib_levels(1.10, 1.00)
    assert round(levels["38.2"], 4) == 1.0618
    assert round(levels["50"], 4) == 1.0500
    assert round(levels["61.8"], 4) == 1.0382
    assert round(levels["78.6"], 4) == 1.0214
    low, high = zone_bounds(levels)
    assert round(high, 4) == 1.0618
    assert round(low, 4) == 1.0382


def test_fib_a_low_is_lowest_of_20_before_peak():
    series = _series()
    fib = compute_fib(_sig(series), series)
    assert fib.low == 1.00
    assert fib.high == 1.10


def test_fib_h_counts_from_the_signal_candle_inclusive():
    series = _base_before_peak() + [_signal()]
    # Le signal lui-même est le sommet tant qu'aucune bougie suivante ne le dépasse.
    series.append(candle(21, 1.03, 1.035, 1.02, 1.03, 100))
    series.append(candle(22, 1.03, 1.034, 1.02, 1.025, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.high == 1.04
    assert fib.confirmed is True


def test_fib_b_peak_confirmed_by_two_closed_candles():
    series = _base_before_peak() + [_signal(), _peak(), _confirm()[0]]
    fib = compute_fib(_sig(series), series)
    assert fib.confirmed is False
    series.append(_confirm()[1])
    fib = compute_fib(_sig(series), series)
    assert fib.confirmed is True
    assert fib.high == 1.10


def test_fib_unclosed_candle_does_not_confirm_or_enter():
    series = _base_before_peak() + [_signal(), _peak(), _confirm()[0]]
    forming = candle(23, 1.085, 1.085, 1.07, 1.075, 120, closed=False)
    series.append(forming)
    fib = compute_fib(_sig(series), series)
    assert fib.confirmed is False
    ready = _series()
    ready[-1] = candle(25, 1.055, 1.08, 1.05, 1.078, 140, closed=False)
    assert fibonacci(_sig(ready), ready).yes is False


def test_fib_c_impulse_requires_two_percent():
    base = [candle(i, 1.00, 1.005, 1.00, 1.002, 100) for i in range(20)]
    signal = candle(20, 1.00, 1.008, 1.00, 1.006, 400)
    peak = candle(21, 1.006, 1.01, 1.004, 1.008, 120)
    confirm = [candle(22, 1.008, 1.009, 1.006, 1.007, 100), candle(23, 1.007, 1.008, 1.005, 1.006, 100)]
    series = base + [signal, peak, *confirm]
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0)
    fib = compute_fib(sig, series)
    assert fib.impulse_ok is False
    verdict = fibonacci(sig, series)
    assert verdict.yes is False
    assert "impulsion" in verdict.reason
    assert verdict.rule == "impulsion"


def test_fib_d_zone_requires_low_to_reach_382():
    series = _series()
    fib = compute_fib(_sig(series), series)
    assert round(fib.level_382, 4) == 1.0618
    assert round(fib.level_618, 4) == 1.0382
    assert fib.pullback_seen is True


def test_fib_e_low_above_382_is_not_a_pullback():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    # Bas 1,065 : au-dessus de 1,0618, la zone n'est pas atteinte.
    series.append(candle(24, 1.075, 1.08, 1.065, 1.07, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.pullback_seen is False
    assert fibonacci(_sig(series), series).yes is False


def test_fib_low_of_1055_does_not_reach_382():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    series.append(candle(24, 1.075, 1.075, 1.055, 1.06, 100))
    assert compute_fib(_sig(series), series).pullback_seen is True
    shallow = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    shallow.append(candle(24, 1.075, 1.075, 1.0620, 1.07, 100))
    assert compute_fib(_sig(shallow), shallow).pullback_seen is False


def test_fib_f_entry_green_above_previous_high_and_close_at_least_618():
    series = _series()
    verdict = fibonacci(_sig(series), series)
    assert verdict.yes is True
    assert "ENTRÉE" in verdict.reason

    weak = _series()
    weak[-1] = candle(25, 1.055, 1.06, 1.05, 1.058, 140)
    assert fibonacci(_sig(weak), weak).yes is False

    red = _series()
    red[-1] = candle(25, 1.08, 1.085, 1.05, 1.078, 140)
    assert fibonacci(_sig(red), red).yes is False


def test_fib_g_cancel_below_786():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    series.append(candle(24, 1.07, 1.07, 1.0213, 1.03, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.cancelled is True
    assert round(fib.level_786, 4) == 1.0214
    assert fibonacci(_sig(series), series).yes is False
    assert tracking_done(_sig(series), series) is True


def test_fib_g_new_high_before_pullback_recalculates():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    series.append(candle(24, 1.075, 1.12, 1.07, 1.11, 150))
    fib = compute_fib(_sig(series), series)
    assert fib.high == 1.12
    assert fib.confirmed is False
    assert fib.pullback_seen is False


def test_fib_expires_after_20_candles_without_entry():
    series = _base_before_peak() + [_signal(), _peak()]
    for i in range(20):
        series.append(candle(22 + i, 1.08, 1.09, 1.07, 1.08, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.expired is False
    series.append(candle(42, 1.08, 1.09, 1.07, 1.08, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.expired is True
    assert tracking_done(_sig(series), series) is True


def test_fib_entry_close_must_stay_below_h():
    series = _series()
    series[-1] = candle(25, 1.09, 1.10, 1.05, 1.10, 140)
    assert fibonacci(_sig(series), series).yes is False
    series[-2] = candle(24, 1.04, 1.038, 1.03, 1.032, 120)
    series[-1] = candle(25, 1.032, 1.05, 1.03, 1.0382, 140)
    verdict = fibonacci(_sig(series), series)
    assert verdict.yes is True
    assert "ENTRÉE" in verdict.reason


def test_fib_cancel_if_no_confirmed_high_20_candles_after_signal():
    series = _base_before_peak() + [_signal()]
    for i in range(19):
        series.append(candle(21 + i, 1.03, 1.05 + i * 0.01, 1.02, 1.04, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.cancelled is False
    series.append(candle(40, 1.04, 1.30, 1.03, 1.10, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.cancelled is True
    assert "pas de H confirmé" in fib.reason
    assert tracking_done(_sig(series), series) is True


def test_fib_new_high_before_entry_recalculates():
    series = _series()
    series.append(candle(26, 1.078, 1.12, 1.07, 1.11, 150))
    fib = compute_fib(_sig(series), series)
    assert fib.high == 1.12
    assert fib.confirmed is False
    assert fib.pullback_seen is False
    assert fibonacci(_sig(series), series).yes is False


def test_one_buy_per_signal():
    series = _series()
    sig = _sig(series)
    first = fibonacci(sig, series)
    assert first.yes is True
    sig.bought = True
    second = fibonacci(sig, series)
    assert second.yes is False
    assert "un seul achat" in second.reason
