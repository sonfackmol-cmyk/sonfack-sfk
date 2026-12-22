from sonfack_sfk.agents.sniper import compute_fib, evaluate as sniper, fib_levels, tracking_done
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
    # Entre dans la zone 1,0618 – 1,0382.
    return candle(24, 1.075, 1.075, 1.05, 1.055, 120)


def _entry():
    # Verte, clôture au-dessus du haut précédent 1,07, clôture >= 1,0382.
    return candle(25, 1.055, 1.08, 1.05, 1.078, 140)


def _series(extra=None):
    rows = _base_before_peak() + [_signal(), _peak(), *_confirm(), _pullback(), _entry()]
    if extra:
        rows.extend(extra)
    return rows


def _sig(series):
    signal = series[20]
    return Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0, breakout_level=1.01)


def test_fib_numeric_example_levels():
    levels = fib_levels(1.10, 1.00)
    assert round(levels["38.2"], 4) == 1.0618
    assert round(levels["50"], 4) == 1.0500
    assert round(levels["61.8"], 4) == 1.0382
    assert round(levels["78.6"], 4) == 1.0214


def test_fib_a_low_is_lowest_of_20_before_peak():
    series = _series()
    fib = compute_fib(_sig(series), series)
    assert fib.low == 1.00
    assert fib.high == 1.10


def test_fib_b_peak_confirmed_by_two_closed_candles():
    series = _base_before_peak() + [_signal(), _peak(), _confirm()[0]]
    fib = compute_fib(_sig(series), series)
    assert fib.confirmed is False
    series.append(_confirm()[1])
    fib = compute_fib(_sig(series), series)
    assert fib.confirmed is True
    assert fib.high == 1.10


def test_fib_c_impulse_requires_two_percent():
    # Sommet trop proche du creux : (1,01 - 1,00) / 1,00 < 2 %.
    base = [candle(i, 1.00, 1.005, 1.00, 1.002, 100) for i in range(20)]
    signal = candle(20, 1.00, 1.008, 1.00, 1.006, 400)
    peak = candle(21, 1.006, 1.01, 1.004, 1.008, 120)
    confirm = [candle(22, 1.008, 1.009, 1.006, 1.007, 100), candle(23, 1.007, 1.008, 1.005, 1.006, 100)]
    series = base + [signal, peak, *confirm]
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0)
    fib = compute_fib(sig, series)
    assert fib.impulse_ok is False
    assert sniper(sig, series).setup != "C"


def test_fib_d_and_example_buy_zone():
    series = _series()
    fib = compute_fib(_sig(series), series)
    assert round(fib.level_382, 4) == 1.0618
    assert round(fib.level_618, 4) == 1.0382
    assert fib.pullback_seen is True


def test_fib_e_price_must_reenter_zone():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    # Reste au-dessus de 1,0618 : pas encore dans la zone.
    series.append(candle(24, 1.075, 1.08, 1.065, 1.07, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.pullback_seen is False
    assert sniper(_sig(series), series).yes is False


def test_fib_f_entry_green_above_previous_high_and_close_at_least_618():
    series = _series()
    verdict = sniper(_sig(series), series)
    assert verdict.yes is True
    assert verdict.setup == "C"

    # Clôture sous le haut de la bougie précédente.
    weak = _series()
    weak[-1] = candle(25, 1.055, 1.06, 1.05, 1.058, 140)
    assert sniper(_sig(weak), weak).setup != "C"

    # Rouge.
    red = _series()
    red[-1] = candle(25, 1.08, 1.085, 1.05, 1.078, 140)
    assert sniper(_sig(red), red).setup != "C"


def test_fib_g_cancel_below_786():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    series.append(candle(24, 1.07, 1.07, 1.0213, 1.03, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.cancelled is True
    assert round(fib.level_786, 4) == 1.0214
    assert sniper(_sig(series), series).yes is False


def test_fib_g_new_high_before_pullback_recalculates():
    series = _base_before_peak() + [_signal(), _peak(), *_confirm()]
    series.append(candle(24, 1.075, 1.12, 1.07, 1.11, 150))
    fib = compute_fib(_sig(series), series)
    assert fib.high == 1.12
    assert fib.confirmed is False
    assert fib.pullback_seen is False


def test_fib_g_expires_10_candles_after_peak():
    series = _base_before_peak() + [_signal(), _peak()]
    for i in range(11):
        series.append(candle(22 + i, 1.08, 1.09, 1.07, 1.08, 100))
    fib = compute_fib(_sig(series), series)
    assert fib.expired is True
    assert tracking_done(_sig(series), series) is True


def test_priority_c_over_a_and_b(monkeypatch):
    series = _series()
    # Même si A et B sont réactivés, C passe d'abord.
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_A_ENABLED", True)
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_B_ENABLED", True)
    verdict = sniper(_sig(series), series)
    assert verdict.yes is True
    assert verdict.setup == "C"


def test_one_buy_per_signal():
    series = _series()
    sig = _sig(series)
    first = sniper(sig, series)
    assert first.yes is True
    sig.bought = True
    second = sniper(sig, series)
    assert second.yes is False
    assert "un seul achat" in second.reason
