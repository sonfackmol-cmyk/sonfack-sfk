"""Contrôles du cahier des charges : seuils exacts, bornes, tableau de bord."""

import time
from datetime import datetime, timezone
from pathlib import Path

from sonfack_sfk.agents.filtre import ask_liquidity_usdt, evaluate as filtre
from sonfack_sfk.agents.marche import evaluate as marche
from sonfack_sfk.agents.maitre import evaluate as maitre
from sonfack_sfk.agents.risque import RiskState, evaluate as risque
from sonfack_sfk.agents.scout import evaluate as scout
from sonfack_sfk.agents.sniper import evaluate as sniper
from sonfack_sfk.agents.sortie import plan_exit
from sonfack_sfk.agents.tendance import evaluate as tendance
from sonfack_sfk.clock import kuwait_day_key
from sonfack_sfk.config import (
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    DATA_MAX_AGE_SECONDS,
    DECISION_LATENCY_BUDGET_MS,
    FEE_RATE,
    MAX_POSITIONS,
    POSITION_SIZE_USDT,
)
from sonfack_sfk.models import AgentVerdict, BookTop, Position, Signal
from sonfack_sfk.pairs import needs_daily_check, verify_against_exchange
from tests.helpers import candle, flat_series

ROOT = Path(__file__).resolve().parents[1]


def _yes():
    return AgentVerdict("X", True, "ok")


def _book(spread_pct=0.05):
    mid = 1.0
    half = mid * (spread_pct / 100.0) / 2
    return BookTop(bid=mid - half, ask=mid + half)


def test_capital_and_fee_constants():
    assert BOT_CAPITAL_USDT == 100.0
    assert POSITION_SIZE_USDT == 20.0
    assert MAX_POSITIONS == 2
    assert FEE_RATE == 0.001
    assert DAILY_TARGET_USDT == 30.0
    assert DATA_MAX_AGE_SECONDS == 3.0
    assert DECISION_LATENCY_BUDGET_MS == 200.0


def test_filtre_boundaries_are_inclusive_except_strict_rejects():
    assert filtre(
        "PEPEUSDT",
        quote_volume_24h=5_000_000,
        book=_book(0.15),
        asks=[(1.0, 2000)],
        last_price=1.0,
        price_15m_ago=1.0,
        status="TRADING",
    ).yes is True
    # hausse de exactement 8 % : autorisée ; au-delà : refus
    assert filtre(
        "PEPEUSDT",
        quote_volume_24h=6_000_000,
        book=_book(),
        asks=[(1.08, 3000)],
        last_price=1.08,
        price_15m_ago=1.0,
        status="TRADING",
    ).yes is True
    assert filtre(
        "PEPEUSDT",
        quote_volume_24h=6_000_000,
        book=_book(),
        asks=[(1.0801, 3000)],
        last_price=1.0801,
        price_15m_ago=1.0,
        status="TRADING",
    ).yes is False
    # hors de +0,5 % : ne compte pas dans les 2 000 USDT
    assert ask_liquidity_usdt([(1.006, 10_000)], 1.0) == 0.0
    assert ask_liquidity_usdt([(1.005, 2000 / 1.005)], 1.0) >= 1999.0
    assert filtre(
        "PEPEUSDT",
        quote_volume_24h=6_000_000,
        book=_book(),
        asks=[(1.006, 10_000)],
        last_price=1.0,
        price_15m_ago=1.0,
        status="TRADING",
    ).yes is False


def test_marche_drop_of_exactly_0_8_pct_is_allowed():
    rising = [candle(i, 100 + i, 101 + i, 99 + i, 100.5 + i, 10) for i in range(60)]
    assert marche(btc_price=99.2, btc_price_15m_ago=100, btc_m15=rising).yes is True
    assert marche(btc_price=99.19, btc_price_15m_ago=100, btc_m15=rising).yes is False


def test_tendance_requires_m15_strictly_above_ema50():
    rising5 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(40)]
    rising15 = [candle(i, 10 + i * 0.1, 10.2 + i * 0.1, 9.9 + i * 0.1, 10.15 + i * 0.1, 10) for i in range(60)]
    from sonfack_sfk.indicators import ema

    ema50 = ema([c.close for c in rising15], 50)
    assert tendance("PEPEUSDT", rising5, rising15, ema50).yes is False
    assert tendance("PEPEUSDT", rising5, rising15, ema50 + 0.01).yes is True


def test_sniper_pullback_and_ema_touch_must_be_inside_candle(monkeypatch):
    monkeypatch.setattr("sonfack_sfk.config.SNIPER_SETUP_B_ENABLED", True)
    # La bougie signal reste sous le plus haut des 20 précédentes : pas de cassure.
    base = [candle(i, 1.0, 1.010, 0.998, 1.0, 100) for i in range(30)]
    signal = candle(30, 1.0, 1.008, 0.999, 1.004, 400)
    touch = candle(31, 1.004, 1.005, 0.990, 0.995, 120)
    confirm = candle(32, 0.995, 1.007, 0.994, 1.006, 150)
    sig = Signal(symbol="PEPEUSDT", candle=signal, volume_ratio=4.0, created_ms=0, breakout_level=1.010)
    verdict = sniper(sig, base + [signal, touch, confirm])
    assert verdict.yes is True
    assert "repli" in verdict.reason

    # Bougie entièrement sous l'EMA21 : le prix n'a pas touché l'EMA.
    below = candle(31, 0.990, 0.991, 0.980, 0.985, 120)
    # La confirmation reste au-dessus de l'EMA21, sans la toucher.
    no_touch_confirm = candle(32, 1.004, 1.007, 1.003, 1.006, 150)
    missed = sniper(sig, base + [signal, below, no_touch_confirm])
    assert missed.yes is False


def test_risk_pause_blocks_buys_during_the_pause():
    state = RiskState(
        open_symbols=[],
        bot_cash_usdt=100,
        daily_pnl_net=-2,
        consecutive_losses=2,
        pause_until_ms=10_000,
        stopped_until_next_day=False,
        target_reached=False,
        now_ms=1_000,
    )
    verdict = risque("PEPEUSDT", state)
    assert verdict.yes is False
    assert "15 min" in verdict.reason
    state.now_ms = 10_000
    assert risque("PEPEUSDT", state).yes is True


def test_maitre_freshness_and_latency_budget():
    kwargs = dict(
        scout_yes=True,
        filtre=_yes(),
        marche=_yes(),
        tendance=_yes(),
        sniper=_yes(),
        risque=_yes(),
        bot_cash_usdt=100,
        exchange_usdt_free=500,
        already_in_position=False,
        pending_buy=False,
        data_age_seconds=3.0,
        buys_halted=False,
        decision_latency_ms=199.9,
    )
    assert maitre("PEPEUSDT", **kwargs).yes is True
    stale = dict(kwargs)
    stale["data_age_seconds"] = 3.01
    assert maitre("PEPEUSDT", **stale).yes is False
    slow = dict(kwargs)
    slow["decision_latency_ms"] = 200.0
    assert maitre("PEPEUSDT", **slow).yes is False
    poor = dict(kwargs)
    poor["bot_cash_usdt"] = 19.99
    assert maitre("PEPEUSDT", **poor).yes is False


def test_sortie_uses_remaining_quantity_after_partial_fill():
    pos = Position(
        symbol="PEPEUSDT",
        qty=10,
        entry_price=1.0,
        entry_quote=20,
        entry_fee=0.02,
        opened_ms=0,
        remaining_qty=4,
        oco_list_id=9,
    )
    plan = plan_exit(pos, 1.0, 15 * 60 * 1000)
    assert plan.action == "MARKET_SELL"
    assert plan.qty == 4


def test_kuwait_day_resets_at_midnight_kuwait():
    before = datetime(2026, 12, 21, 20, 59, tzinfo=timezone.utc)
    after = datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)
    assert kuwait_day_key(before) == "2026-12-21"
    assert kuwait_day_key(after) == "2026-12-22"


def test_meme_list_daily_verification_keeps_only_trading_usdt(tmp_path):
    path = tmp_path / "meme.json"
    path.write_text('{"symbols":["PEPEUSDT","OLDUSDT","BTCBTC"],"updated_at":"2020-01-01T00:00:00Z"}', encoding="utf-8")
    assert needs_daily_check({"updated_at": "2020-01-01"}, "2026-12-22") is True
    data = verify_against_exchange(
        {
            "PEPEUSDT": {"status": "TRADING", "quoteAsset": "USDT", "isSpotTradingAllowed": True},
            "OLDUSDT": {"status": "BREAK", "quoteAsset": "USDT", "isSpotTradingAllowed": True},
            "BTCBTC": {"status": "TRADING", "quoteAsset": "BTC", "isSpotTradingAllowed": True},
        },
        path,
    )
    assert data["symbols"] == ["PEPEUSDT"]


def test_full_decision_chain_under_200ms():
    candles = flat_series(60, volume=100)
    candles[-1] = candle(59, 1.0, 1.1, 0.99, 1.05, 400)
    m5 = flat_series(40, price=1.0, green=True)
    m15 = flat_series(60, price=1.0, green=True)
    btc = [candle(i, 100 + i, 101 + i, 99 + i, 100.5 + i, 10) for i in range(60)]
    t0 = time.perf_counter()
    scout("PEPEUSDT", candles)
    filtre(
        "PEPEUSDT",
        quote_volume_24h=6_000_000,
        book=_book(),
        asks=[(1.0, 3000)],
        last_price=1.0,
        price_15m_ago=1.0,
        status="TRADING",
    )
    marche(btc_price=160, btc_price_15m_ago=160, btc_m15=btc)
    tendance("PEPEUSDT", m5, m15, 1.2)
    risque(
        "PEPEUSDT",
        RiskState([], 100, 0, 0, 0, False, False, 1),
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 200.0


def test_dashboard_shows_required_french_items():
    html = (ROOT / "src/sonfack_sfk/static/index.html").read_text(encoding="utf-8")
    for label in (
        "SONFACK SFK",
        "Solde bot",
        "Gain du jour",
        "Positions",
        "Trades",
        "Refus",
        "État des agents",
        "STOP",
        "+30 USDT",
        "capital bot 100 USDT",
        "Setup actif : C Fibonacci",
    ):
        assert label in html
    login = (ROOT / "src/sonfack_sfk/static/login.html").read_text(encoding="utf-8")
    assert "Mot de passe" in login
    main = (ROOT / "src/sonfack_sfk/main.py").read_text(encoding="utf-8")
    assert "DASHBOARD_PASSWORD" in main or "dashboard_password" in main
    assert "/api/stop" in main


def test_telegram_alerts_are_french_and_orders_stay_on_demo_ws():
    engine = (ROOT / "src/sonfack_sfk/engine.py").read_text(encoding="utf-8")
    assert "SONFACK SFK démarré" in engine
    assert "ACHAT" in engine and "VENTE" in engine
    ws = (ROOT / "src/sonfack_sfk/binance/ws_api.py").read_text(encoding="utf-8")
    assert "DEMO_WS_API" in ws
    assert '"side": "BUY"' in ws
    assert '"side": "SELL"' in ws
    assert "MARGIN" not in ws
    config = (ROOT / "src/sonfack_sfk/config.py").read_text(encoding="utf-8")
    assert "wss://demo-ws-api.binance.com/ws-api/v3" in config
    assert "https://demo-api.binance.com/api" in config
