from sonfack_sfk.agents.filtre import evaluate as filtre
from sonfack_sfk.agents.marche import evaluate as marche
from sonfack_sfk.agents.maitre import evaluate as maitre
from sonfack_sfk.agents.risque import RiskState, evaluate as risque, pause_after_close
from sonfack_sfk.agents.scout import evaluate as scout, rank_signals, volume_ratio
from sonfack_sfk.agents.sniper import evaluate as sniper
from sonfack_sfk.agents.sortie import evaluate as sortie_eval, plan_exit, sl_price, tp_price, trailed_sl_price
from sonfack_sfk.agents.tendance import evaluate as tendance
from sonfack_sfk.config import POSITION_SIZE_USDT
from sonfack_sfk.models import AgentVerdict, BookTop, Position, Signal
from tests.helpers import candle, flat_series


def test_scout_requires_green_and_3x_volume():
    candles = flat_series(21, volume=100)
    # dernière rouge
    candles[-1] = candle(20, 1.0, 1.0, 0.9, 0.95, 400)
    v = scout("PEPEUSDT", candles)
    assert v.yes is False
    candles[-1] = candle(20, 1.0, 1.1, 0.99, 1.05, 299)
    v = scout("PEPEUSDT", candles)
    assert v.yes is False
    candles[-1] = candle(20, 1.0, 1.1, 0.99, 1.05, 300)
    v = scout("PEPEUSDT", candles)
    assert v.yes is True
    assert volume_ratio(candles) == 3.0


def test_scout_priority_highest_ratio():
    a = AgentVerdict("SCOUT", True, "a")
    b = AgentVerdict("SCOUT", True, "b")
    ranked = rank_signals([("AAA", a, 3.1), ("BBB", b, 5.0)])
    assert ranked[0][0] == "BBB"


def _book(spread_pct=0.05):
    mid = 1.0
    half = mid * (spread_pct / 100.0) / 2
    return BookTop(bid=mid - half, ask=mid + half)


def test_filtre_thresholds():
    ok = filtre(
        "PEPEUSDT",
        quote_volume_24h=5_000_000,
        book=_book(0.149),
        asks=[(1.0, 2000)],
        last_price=1.0,
        price_15m_ago=1.0,
        status="TRADING",
    )
    assert ok.yes is True
    assert filtre("PEPEUSDT", quote_volume_24h=4_999_999, book=_book(), asks=[(1.0, 3000)], last_price=1.0, price_15m_ago=1.0, status="TRADING").yes is False
    assert filtre("PEPEUSDT", quote_volume_24h=6_000_000, book=_book(0.151), asks=[(1.0, 3000)], last_price=1.0, price_15m_ago=1.0, status="TRADING").yes is False
    assert filtre("PEPEUSDT", quote_volume_24h=6_000_000, book=_book(), asks=[(1.0, 1999)], last_price=1.0, price_15m_ago=1.0, status="TRADING").yes is False
    assert filtre("PEPEUSDT", quote_volume_24h=6_000_000, book=_book(), asks=[(1.081, 3000)], last_price=1.081, price_15m_ago=1.0, status="TRADING").yes is False
    assert filtre("PEPEUSDT", quote_volume_24h=6_000_000, book=_book(), asks=[(1.0, 3000)], last_price=1.0, price_15m_ago=1.0, status="HALT").yes is False


def test_marche_btc_drop_and_ema():
    m15 = flat_series(60, price=100)
    # série haussière pour EMA
    rising = [candle(i, 100 + i, 101 + i, 99 + i, 100.5 + i, 10) for i in range(60)]
    ok = marche(btc_price=100, btc_price_15m_ago=100, btc_m15=rising)
    assert ok.yes is True
    drop = marche(btc_price=99.1, btc_price_15m_ago=100, btc_m15=rising)
    assert drop.yes is False
    falling = [candle(i, 200 - i, 201 - i, 199 - i, 199.5 - i, 10) for i in range(60)]
    below = marche(btc_price=140, btc_price_15m_ago=140, btc_m15=falling)
    assert below.yes is False


def test_tendance_requires_ema_stack():
    rising5 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(40)]
    rising15 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(60)]
    last = rising15[-1].close + 1
    assert tendance("PEPEUSDT", rising5, rising15, last).yes is True
    falling5 = [candle(i, 20 - i * 0.1, 20.1 - i * 0.1, 19.8 - i * 0.1, 19.9 - i * 0.1, 10) for i in range(40)]
    assert tendance("PEPEUSDT", falling5, rising15, last).yes is False


def test_sniper_breakout_retest(monkeypatch):
    # 20 bougies sous 1.0, signal clôture au-dessus, retest, verte au-dessus
    base = [candle(i, 0.98, 1.0, 0.97, 0.99, 100) for i in range(20)]
    signal = candle(20, 0.99, 1.03, 0.99, 1.02, 400)
    retest = candle(21, 1.02, 1.021, 0.999, 1.001, 120)  # touche N=1.0 ±0.2%
    # Le sommet monte encore : C n'est pas confirmé, A peut entrer.
    confirm = candle(22, 1.001, 1.04, 1.000, 1.025, 150)
    series = base + [signal, retest, confirm]
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0, breakout_level=1.0)
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_A_ENABLED", True)
    v = sniper(sig, series)
    assert v.yes is True
    assert "cassure-retest" in v.reason
    assert v.setup == "A"


def test_sniper_default_is_setup_c_only():
    from sonfack_sfk.config import (
        SNIPER_SETUP_A_ENABLED,
        SNIPER_SETUP_B_ENABLED,
        SNIPER_SETUP_C_ENABLED,
        sniper_active_setup_label,
    )

    assert SNIPER_SETUP_A_ENABLED is False
    assert SNIPER_SETUP_B_ENABLED is False
    assert SNIPER_SETUP_C_ENABLED is True
    assert sniper_active_setup_label() == "Setup actif : C Fibonacci"

    base = [candle(i, 0.98, 1.0, 0.97, 0.99, 100) for i in range(20)]
    signal = candle(20, 0.99, 1.03, 0.99, 1.02, 400)
    retest = candle(21, 1.02, 1.021, 0.999, 1.001, 120)
    confirm = candle(22, 1.001, 1.04, 1.000, 1.025, 150)
    series = base + [signal, retest, confirm]
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0, breakout_level=1.0)
    verdict = sniper(sig, series)
    assert verdict.yes is False
    assert verdict.setup != "A"


def test_sniper_window_expires(monkeypatch):
    base = [candle(i, 0.98, 1.0, 0.97, 0.99, 100) for i in range(20)]
    signal = candle(20, 0.99, 1.03, 0.99, 1.02, 400)
    after = [candle(21 + i, 1.02, 1.03, 1.01, 1.02, 100) for i in range(11)]
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0, breakout_level=1.0)
    series = base + [signal] + after
    default = sniper(sig, series)
    assert default.yes is False
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_A_ENABLED", True)
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_C_ENABLED", False)
    v = sniper(sig, series)
    assert v.yes is False
    assert "10 bougies" in v.reason


def test_risque_rules():
    base = dict(
        open_symbols=[],
        bot_cash_usdt=100,
        daily_pnl_net=0,
        consecutive_losses=0,
        pause_until_ms=0,
        stopped_until_next_day=False,
        target_reached=False,
        now_ms=1_000,
    )
    assert risque("PEPEUSDT", RiskState(**base)).yes is True
    assert risque("PEPEUSDT", RiskState(**{**base, "open_symbols": ["A", "B"]})).yes is False
    assert risque("PEPEUSDT", RiskState(**{**base, "open_symbols": ["PEPEUSDT"]})).yes is False
    assert risque("PEPEUSDT", RiskState(**{**base, "daily_pnl_net": -10})).yes is False
    assert risque("PEPEUSDT", RiskState(**{**base, "daily_pnl_net": 30})).yes is False
    assert risque("PEPEUSDT", RiskState(**{**base, "requested_stake_usdt": 40})).yes is False
    assert risque("PEPEUSDT", RiskState(**{**base, "averaging_down": True})).yes is False
    cons, pause, stopped, alert = pause_after_close(pnl_net=-1, daily_pnl_net=-1, consecutive_losses=1, now_ms=0)
    assert cons == 2 and pause == 15 * 60 * 1000 and stopped is False
    cons, pause, stopped, alert = pause_after_close(pnl_net=-1, daily_pnl_net=-5, consecutive_losses=0, now_ms=0)
    assert pause == 60 * 60 * 1000
    cons, pause, stopped, alert = pause_after_close(pnl_net=-1, daily_pnl_net=-10, consecutive_losses=0, now_ms=0)
    assert stopped is True


def test_sortie_levels_and_timeout():
    pos = Position(symbol="PEPEUSDT", qty=10, entry_price=1.0, entry_quote=20, entry_fee=0.02, opened_ms=0, remaining_qty=10)
    assert abs(tp_price(1.0) - 1.027) < 1e-12
    assert abs(sl_price(1.0) - 0.985) < 1e-12
    assert abs(trailed_sl_price(1.0) - 1.003) < 1e-12
    plan = plan_exit(pos, 1.0, 0)
    assert plan.action == "PLACE_OCO"
    pos.oco_list_id = 1
    plan = plan_exit(pos, 1.015, 1000)
    assert plan.action == "MOVE_SL"
    plan = plan_exit(pos, 1.01, 15 * 60 * 1000)
    assert plan.action == "MARKET_SELL"
    plan = plan_exit(pos, 1.01, 1000, sl_ok=False)
    assert plan.action == "EMERGENCY_SELL"
    assert sortie_eval(pos, 1.01, 1000, sl_ok=False).yes is True


def test_maitre_requires_all_yes_and_fresh_data():
    yes = AgentVerdict("X", True, "ok")
    no = AgentVerdict("FILTRE", False, "spread")
    kwargs = dict(
        scout_yes=True,
        filtre=yes,
        marche=yes,
        tendance=yes,
        sniper=yes,
        risque=yes,
        bot_cash_usdt=100,
        exchange_usdt_free=100,
        already_in_position=False,
        pending_buy=False,
        data_age_seconds=1.0,
        buys_halted=False,
        decision_latency_ms=12.0,
    )
    assert maitre("PEPEUSDT", **kwargs).yes is True
    bad = dict(kwargs)
    bad["filtre"] = no
    assert maitre("PEPEUSDT", **bad).yes is False
    stale = dict(kwargs)
    stale["data_age_seconds"] = 3.01
    assert maitre("PEPEUSDT", **stale).yes is False
    dup = dict(kwargs)
    dup["already_in_position"] = True
    assert maitre("PEPEUSDT", **dup).yes is False
    halt = dict(kwargs)
    halt["buys_halted"] = True
    assert maitre("PEPEUSDT", **halt).yes is False
