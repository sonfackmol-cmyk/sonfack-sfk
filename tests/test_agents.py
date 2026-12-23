from sonfack_sfk.agents.filtre import evaluate as filtre
from sonfack_sfk.agents.marche import evaluate as marche
from sonfack_sfk.agents.maitre import evaluate as maitre
from sonfack_sfk.agents.risque import RiskState, evaluate as risque, pause_after_close
from sonfack_sfk.agents.scout import evaluate as scout, rank_signals, volume_ratio
from sonfack_sfk.agents.fibonacci import evaluate as fibonacci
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


def test_marche_refuses_when_more_than_half_drop_more_than_2_pct():
    # 4 coins : exactement la moitié à −2,01 % reste autorisée ; 3/4 est un refus.
    assert marche([-2.01, -2.01, 0.0, 1.0]).yes is True
    assert marche([-2.01, -2.01, -2.5, 1.0]).yes is False
    # exactement −2 % ne compte pas comme une perte de plus de 2 %
    assert marche([-2.0, -2.0, -2.0, 0.5]).yes is True
    assert marche([]).yes is False


def test_tendance_requires_ema_stack():
    rising5 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(40)]
    rising15 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(60)]
    assert tendance("PEPEUSDT", rising5, rising15, 0.0).yes is True
    falling5 = [candle(i, 20 - i * 0.1, 20.1 - i * 0.1, 19.8 - i * 0.1, 19.9 - i * 0.1, 10) for i in range(40)]
    assert tendance("PEPEUSDT", falling5, rising15, 999.0).yes is False


def test_fibonacci_says_entree_only_on_pullback_entry():
    from tests.test_fibonacci import _series, _sig

    series = _series()
    verdict = fibonacci(_sig(series), series)
    assert verdict.yes is True
    assert verdict.agent == "FIBONACCI"
    assert "ENTRÉE" in verdict.reason


def test_setups_a_and_b_are_gone(monkeypatch):
    import sonfack_sfk.config as config

    assert not hasattr(config, "SNIPER_SETUP_A_ENABLED")
    assert not hasattr(config, "SNIPER_SETUP_B_ENABLED")
    assert not hasattr(config, "SNIPER_SETUP_C_ENABLED")
    monkeypatch.setenv("STRATEGY_MODE", "V3")
    assert config.strategy_label() == "Stratégie unique : repli Fibonacci V3"
    monkeypatch.delenv("STRATEGY_MODE", raising=False)
    assert config.strategy_mode() == "GROK"
    assert not hasattr(config, "FIB_ZONE")
    assert not hasattr(config, "fib_zone")
    assert config.zone_label() == "ZONE : 38,2 % – 61,8 %"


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


def test_engine_uses_sortie_module_for_exits():
    from sonfack_sfk import engine as engine_mod

    assert hasattr(engine_mod.sortie, "tp_price")
    assert hasattr(engine_mod.sortie, "sl_price")
    assert hasattr(engine_mod.sortie, "plan_exit")
    assert abs(engine_mod.sortie.tp_price(1.0) - 1.027) < 1e-12


def test_maitre_requires_all_yes_and_fresh_data():
    yes = AgentVerdict("X", True, "ok")
    no = AgentVerdict("FILTRE", False, "spread")
    kwargs = dict(
        scout_yes=True,
        filtre=yes,
        marche=yes,
        tendance=yes,
        fibonacci=AgentVerdict("FIBONACCI", True, "PEPEUSDT: ENTRÉE"),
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
