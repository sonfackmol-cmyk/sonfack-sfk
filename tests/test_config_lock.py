import os

import pytest

from sonfack_sfk.config import (
    ALLOW_LIVE_TRADING,
    DEMO_REST_API,
    DEMO_STREAM,
    DEMO_WS_API,
    LIVE_TRADING_HARD_LOCK,
    TRADING_MODE,
    LiveTradingLockedError,
    assert_demo_only,
)


def test_demo_endpoints_locked():
    assert TRADING_MODE == "DEMO"
    assert LIVE_TRADING_HARD_LOCK is True
    assert ALLOW_LIVE_TRADING is False
    assert DEMO_REST_API == "https://demo-api.binance.com/api"
    assert DEMO_WS_API == "wss://demo-ws-api.binance.com/ws-api/v3"
    assert DEMO_STREAM == "wss://demo-stream.binance.com/ws"
    assert_demo_only()


def test_live_env_rejected(monkeypatch):
    monkeypatch.setenv("TRADING_MODE", "LIVE")
    with pytest.raises(LiveTradingLockedError):
        assert_demo_only()
    monkeypatch.setenv("TRADING_MODE", "DEMO")
    monkeypatch.setenv("ALLOW_LIVE_TRADING", "true")
    with pytest.raises(LiveTradingLockedError):
        assert_demo_only()
