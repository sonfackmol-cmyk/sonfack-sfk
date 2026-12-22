import pytest

from sonfack_sfk.config import LiveTradingLockedError, assert_public_market_url, execution_mode
from sonfack_sfk.paper import PaperFillError, simulate_market_buy, simulate_market_sell


ASKS = [["1.00", "10"], ["1.10", "10"], ["1.20", "10"]]
BIDS = [["0.99", "10"], ["0.90", "10"], ["0.80", "10"]]


def test_buy_walks_asks_and_charges_fee():
    fill = simulate_market_buy(ASKS, 15.0, step_size=0.1, min_qty=0.1, min_notional=5.0)
    # 10 à 1.00 = 10 USDT, puis 4.5454... à 1.10, arrondi au lot 0.1
    assert fill["qty"] == pytest.approx(14.5)
    assert fill["quote"] == pytest.approx(10.0 + 4.5 * 1.10)
    assert fill["price"] == pytest.approx(fill["quote"] / fill["qty"])
    assert fill["fee"] == pytest.approx(fill["quote"] * 0.001)
    assert fill["price"] > 1.0


def test_sell_walks_bids_and_charges_fee():
    fill = simulate_market_sell(BIDS, 12.0, step_size=0.1, min_qty=0.1, min_notional=5.0)
    assert fill["qty"] == pytest.approx(12.0)
    assert fill["quote"] == pytest.approx(10 * 0.99 + 2 * 0.90)
    assert fill["fee"] == pytest.approx(fill["quote"] * 0.001)
    assert fill["partial"] is False


def test_lot_size_rounds_down():
    fill = simulate_market_buy(ASKS, 10.0, step_size=1.0, min_qty=1.0, min_notional=5.0)
    assert fill["qty"] == 10.0


def test_min_notional_rejected():
    with pytest.raises(PaperFillError):
        simulate_market_buy([["1.00", "1"]], 4.0, step_size=0.1, min_qty=0.1, min_notional=5.0)


def test_empty_book_does_not_invent_price():
    with pytest.raises(PaperFillError):
        simulate_market_sell([], 1.0, step_size=0.1, min_qty=0.1, min_notional=5.0)


def test_paper_is_default_without_keys(monkeypatch):
    monkeypatch.delenv("EXECUTION_MODE", raising=False)
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    assert execution_mode() == "PAPER"
    monkeypatch.setenv("EXECUTION_MODE", "DEMO_ACCOUNT")
    assert execution_mode() == "PAPER"


def test_keys_alone_do_not_leave_paper(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "demo-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "demo-secret")
    monkeypatch.setenv("EXECUTION_MODE", "PAPER")
    assert execution_mode() == "PAPER"


def test_demo_orders_only_when_requested_and_keys_are_set(monkeypatch):
    monkeypatch.setenv("BINANCE_API_KEY", "demo-key")
    monkeypatch.setenv("BINANCE_API_SECRET", "demo-secret")
    monkeypatch.setenv("EXECUTION_MODE", "DEMO_ACCOUNT")
    assert execution_mode() == "DEMO_ACCOUNT"


def test_live_execution_mode_rejected(monkeypatch):
    monkeypatch.setenv("EXECUTION_MODE", "LIVE")
    with pytest.raises(LiveTradingLockedError):
        execution_mode()


def test_public_market_urls_allow_data_only():
    assert_public_market_url("https://api.binance.com/api/v3/depth")
    assert_public_market_url("https://data-api.binance.vision/api/v3/ticker/bookTicker")
    assert_public_market_url("https://data-api.binance.vision/api/v3/klines")
    assert_public_market_url("wss://stream.binance.com:9443/ws")
    assert_public_market_url("wss://data-stream.binance.vision/ws")
    with pytest.raises(LiveTradingLockedError):
        assert_public_market_url("https://api.binance.com/api/v3/order")
    with pytest.raises(LiveTradingLockedError):
        assert_public_market_url("wss://ws-api.binance.com/ws-api/v3")
