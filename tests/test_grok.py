import asyncio

import pytest
from fastapi.testclient import TestClient

from sonfack_sfk.config import strategy_mode
from sonfack_sfk.journal import Journal
from sonfack_sfk.models import BookTop, MarketSnapshot, Position
from sonfack_sfk.paper import simulate_grok_buy, simulate_grok_sell
from tests.helpers import candle


class FakeMarket:
    def __init__(self, ask=1.0, bid=0.999):
        self.ask = ask
        self.bid = bid

    async def book_ticker(self, symbol):
        return {
            "bidPrice": str(self.bid),
            "askPrice": str(self.ask),
            "bidQty": "10000",
            "askQty": "10000",
        }

    async def depth(self, symbol, limit=100):
        return {"asks": [[str(self.ask), "10000"]], "bids": [[str(self.bid), "10000"]]}

    async def close(self):
        return None


def _engine(tmp_path, monkeypatch, mode="GROK"):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("STRATEGY_MODE", mode)
    monkeypatch.setenv("EXECUTION_MODE", "PAPER")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "sfk-test-key")
    from sonfack_sfk.engine import Engine

    engine = Engine()
    engine.journal = Journal(tmp_path / "grok.sqlite")
    engine.bot_cash = 100.0
    engine.paper = True
    engine.execution_mode = "PAPER"
    engine.strategy_mode = mode
    engine.market = FakeMarket()
    engine.symbols = ["DOGEUSDT", "PEPEUSDT"]
    engine.filters = {
        "DOGEUSDT": {"step_size": 1.0, "min_qty": 1.0, "min_notional": 1.0, "tick_size": 0.00001},
        "PEPEUSDT": {"step_size": 1.0, "min_qty": 1.0, "min_notional": 1.0, "tick_size": 0.00000001},
    }
    now = int(__import__("time").time() * 1000)
    for symbol, price in (("DOGEUSDT", 1.0), ("PEPEUSDT", 1.0)):
        snap = MarketSnapshot(symbol=symbol, last_price=price, last_event_ms=now)
        snap.book = BookTop(bid=0.999, ask=1.0, ts_ms=now)
        snap.asks = [(1.0, 5000.0)]
        snap.quote_volume_24h = 8_000_000
        snap.candles_m1 = [candle(i, price, price, price, price, 100) for i in range(250)]
        snap.candles_m5 = [candle(i, price, price * 1.01, price * 0.99, price, 100) for i in range(40)]
        snap.candles_m15 = [candle(i, price, price * 1.01, price * 0.99, price, 80) for i in range(60)]
        snap.candles_h1 = [candle(i, price, price * 1.01, price * 0.99, price, 70) for i in range(60)]
        engine.markets[symbol] = snap
    btc = MarketSnapshot(symbol="BTCUSDT", last_price=90000.0, last_event_ms=now)
    btc.candles_m1 = [candle(i, 90000, 90100, 89900, 90000, 10) for i in range(250)]
    engine.markets["BTCUSDT"] = btc
    return engine


def test_strategy_mode_defaults_to_grok(monkeypatch):
    monkeypatch.delenv("STRATEGY_MODE", raising=False)
    assert strategy_mode() == "GROK"
    monkeypatch.setenv("STRATEGY_MODE", "V3")
    assert strategy_mode() == "V3"


def test_grok_fill_uses_ask_slippage_and_fee():
    fill = simulate_grok_buy(1.0, 20.0, step_size=1.0, min_qty=1.0, min_notional=1.0)
    assert fill["price"] == pytest.approx(1.0005)
    assert fill["qty"] == 19.0
    assert fill["fee"] == pytest.approx(fill["quote"] * 0.001)
    sold = simulate_grok_sell(1.0, 19.0, step_size=1.0, min_qty=1.0)
    assert sold["price"] == pytest.approx(0.9995)
    assert sold["fee"] == pytest.approx(sold["quote"] * 0.001)


def test_grok_market_payload(tmp_path, monkeypatch):
    engine = _engine(tmp_path, monkeypatch)
    payload = engine.grok_market()
    assert payload["ok"] is True
    assert payload["strategy_mode"] == "GROK"
    row = payload["symbols"][0]
    for key in (
        "last_price",
        "data_age_s",
        "quote_volume_24h",
        "spread_pct",
        "asks_within_0_5_pct_usdt",
        "change_15m_pct",
        "change_1h_pct",
        "change_4h_pct",
        "ema9_m5",
        "ema21_m5",
        "ema50_m15",
        "ema20_m15",
        "rsi14_m5",
        "rsi14_m15",
        "ema20_h1",
        "ema50_h1",
        "m15",
        "h1",
    ):
        assert key in row
    assert len(row["m15"]) == 20
    assert len(row["m15"][0]) == 5
    assert len(row["h1"]) == 24
    assert len(row["h1"][0]) == 5
    assert payload["context"]["btc"]["symbol"] == "BTCUSDT"
    assert payload["context"]["btc"]["tradable"] is False
    assert payload["context"]["btc"]["last_price"] == 90000.0
    assert payload["context"]["btc"]["change_15m_pct"] == 0.0
    assert payload["context"]["btc"]["change_1h_pct"] == 0.0
    assert payload["context"]["btc"]["change_4h_pct"] == 0.0
    assert payload["context"]["meme_share_down_2pct_15m"] == 0.0
    assert payload["context"]["meme_share_down_2pct_1h"] == 0.0
    assert row["ema20_m15"] is not None
    assert row["rsi14_m15"] is not None
    assert row["ema20_h1"] is not None
    assert row["ema50_h1"] is not None
    assert "BTCUSDT" not in [item["symbol"] for item in payload["symbols"]]
    assert payload["account"]["cash"] == 100.0


def test_grok_buy_respects_limits(tmp_path, monkeypatch):
    engine = _engine(tmp_path, monkeypatch)

    too_big = asyncio.run(engine.grok_buy("DOGEUSDT", 20.01, reason="trop gros"))
    assert too_big["ok"] is False
    assert "20" in too_big["error"]

    engine.buys_halted = True
    stopped = asyncio.run(engine.grok_buy("DOGEUSDT", 20, reason="stop"))
    assert stopped["ok"] is False
    assert "STOP" in stopped["error"]
    engine.buys_halted = False

    engine.markets["DOGEUSDT"].last_event_ms = 1
    engine.market.book_ticker = _fail_book
    stale = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="vieux"))
    assert stale["ok"] is False
    assert "3 s" in stale["error"]
    engine.market = FakeMarket()
    engine.markets["DOGEUSDT"].last_event_ms = int(__import__("time").time() * 1000)

    engine.daily_pnl = -10
    engine.stopped_until_next_day = True
    halted = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="perte"))
    assert halted["ok"] is False
    engine.stopped_until_next_day = False
    engine.daily_pnl = 0

    engine.daily_pnl = 30
    engine.target_reached = True
    target = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="objectif"))
    assert target["ok"] is False
    engine.target_reached = False
    engine.daily_pnl = 0

    engine.pause_until_ms = int(__import__("time").time() * 1000) + 60_000
    engine.consecutive_losses = 2
    paused = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="pause"))
    assert paused["ok"] is False
    engine.pause_until_ms = 0
    engine.consecutive_losses = 0

    first = asyncio.run(engine.grok_buy("DOGEUSDT", 20, reason="premier"))
    assert first["ok"] is True
    assert first["tp_pct"] == 3.0
    assert first["sl_pct"] == 1.5
    assert first["fee"] > 0
    assert engine.positions["DOGEUSDT"].max_hold_seconds == 24 * 60 * 60
    assert engine.positions["DOGEUSDT"].setup == "GROK"

    dup = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="doublon"))
    assert dup["ok"] is False

    second = asyncio.run(engine.grok_buy("PEPEUSDT", 10, reason="deuxième"))
    assert second["ok"] is True
    engine.symbols.append("WIFUSDT")
    engine.markets["WIFUSDT"] = engine.markets["DOGEUSDT"]
    third = asyncio.run(engine.grok_buy("WIFUSDT", 10, reason="troisième"))
    assert third["ok"] is False
    assert "2 positions" in third["error"]

    sold = asyncio.run(engine.grok_sell("DOGEUSDT", "sortie test"))
    assert sold["ok"] is True
    assert sold["trade"]["fees"] > 0
    assert sold["trade"]["status"] == "CLOSED"

    note = engine.grok_note("pas de trade : marché plat")
    assert note["ok"] is True
    decisions = engine.journal.recent_grok_decisions(20)
    actions = {row["action"] for row in decisions}
    assert {"buy", "sell", "note"} <= actions
    assert any(row["reason"] == "pas de trade : marché plat" for row in decisions)


async def _fail_book(symbol):
    raise RuntimeError("carnet coupé")


def test_v3_mode_disables_grok_orders(tmp_path, monkeypatch):
    engine = _engine(tmp_path, monkeypatch, mode="V3")
    refused = asyncio.run(engine.grok_buy("DOGEUSDT", 10, reason="v3"))
    assert refused["ok"] is False
    assert "GROK" in refused["error"]


def test_grok_endpoints_auth_and_limits(tmp_path, monkeypatch):
    monkeypatch.setenv("SFK_SKIP_ENGINE", "1")
    monkeypatch.setenv("DASHBOARD_PASSWORD", "sfk-test-key")
    monkeypatch.setenv("STRATEGY_MODE", "GROK")
    monkeypatch.setenv("EXECUTION_MODE", "PAPER")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import sonfack_sfk.main as main

    engine = _engine(tmp_path, monkeypatch)
    with TestClient(main.app) as client:
        main.engine = engine
        denied = client.get("/api/grok/market")
        assert denied.status_code == 401
        market = client.get("/api/grok/market", headers={"X-SFK-Key": "sfk-test-key"})
        assert market.status_code == 200
        assert market.json()["symbols"]
        bad = client.post(
            "/api/grok/buy",
            headers={"X-SFK-Key": "sfk-test-key"},
            json={"symbol": "DOGEUSDT", "usdt": 25, "reason": "trop"},
        )
        assert bad.status_code == 409
        assert bad.json()["ok"] is False
        bought = client.post(
            "/api/grok/buy",
            headers={"X-SFK-Key": "wrong"},
            json={"symbol": "DOGEUSDT", "usdt": 10, "reason": "non"},
        )
        assert bought.status_code == 401
        ok = client.post(
            "/api/grok/buy",
            headers={"X-SFK-Key": "sfk-test-key"},
            json={"symbol": "DOGEUSDT", "usdt": 10, "reason": "api"},
        )
        assert ok.status_code == 200
        assert ok.json()["ok"] is True
        assert ok.json()["tp_pct"] == 3.0
        btc_buy = client.post(
            "/api/grok/buy",
            headers={"X-SFK-Key": "sfk-test-key"},
            json={"symbol": "BTCUSDT", "usdt": 10, "reason": "interdit"},
        )
        assert btc_buy.status_code == 409
        note = client.post(
            "/api/grok/note",
            headers={"X-SFK-Key": "sfk-test-key"},
            json={"text": "rien à faire"},
        )
        assert note.status_code == 200
        sold = client.post(
            "/api/grok/sell",
            headers={"X-SFK-Key": "sfk-test-key"},
            json={"symbol": "DOGEUSDT", "reason": "fin"},
        )
        assert sold.status_code == 200
        assert sold.json()["trade"]["fees"] > 0
        state_denied = client.get("/api/state")
        assert state_denied.status_code == 401
