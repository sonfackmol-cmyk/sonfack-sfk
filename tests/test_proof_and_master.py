import asyncio

import pytest

from sonfack_sfk.agents.maitre import evaluate as maitre
from sonfack_sfk.models import AgentVerdict


def _yes():
    return AgentVerdict("X", True, "ok")


def _kwargs(**extra):
    base = dict(
        scout_yes=True,
        filtre=_yes(),
        marche=_yes(),
        tendance=_yes(),
        fibonacci=AgentVerdict("FIBONACCI", True, "PEPEUSDT: ENTRÉE"),
        risque=_yes(),
        bot_cash_usdt=100,
        exchange_usdt_free=100,
        already_in_position=False,
        pending_buy=False,
        data_age_seconds=1.0,
        buys_halted=False,
        decision_latency_ms=12.0,
        entry_close=1.0,
        last_price=1.003,
    )
    base.update(extra)
    return base


def test_master_allows_price_exactly_0_3_pct_above_entry_close():
    assert maitre("PEPEUSDT", **_kwargs()).yes is True


def test_master_cancels_when_price_is_more_than_0_3_pct_above_entry_close():
    verdict = maitre("PEPEUSDT", **_kwargs(last_price=1.0031))
    assert verdict.yes is False
    assert verdict.rule == "prix > 0,3 % au-dessus de la clôture d'entrée"
    assert verdict.threshold == "0.3"


def test_proof_script_refuses_without_keys(monkeypatch, tmp_path):
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "proof_demo_trade.py"
    spec = importlib.util.spec_from_file_location("proof_demo_trade", path)
    proof_demo_trade = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proof_demo_trade)
    proof = asyncio.run(proof_demo_trade.run())
    assert proof["ok"] is False
    assert proof["refused"] is True
    assert "aucun ordre" in proof["error"]


def test_paper_is_default_and_demo_proof_refuses_without_keys(monkeypatch):
    monkeypatch.delenv("BINANCE_API_KEY", raising=False)
    monkeypatch.delenv("BINANCE_API_SECRET", raising=False)
    monkeypatch.setenv("EXECUTION_MODE", "PAPER")
    from sonfack_sfk.config import PROOF_TRADE_QUOTE_USDT, binance_credentials, execution_mode

    assert binance_credentials() == ("", "")
    assert execution_mode() == "PAPER"
    assert PROOF_TRADE_QUOTE_USDT == 20.0
    source = (__import__("pathlib").Path(__file__).resolve().parents[1] / "src/sonfack_sfk/engine.py").read_text(encoding="utf-8")
    assert "PublicRest()" in source
    assert "PublicStreams(" in source
    assert "preuve papier : vente test sur carnet réel" in source
    assert "DemoStreams" not in source
    main = (__import__("pathlib").Path(__file__).resolve().parents[1] / "src/sonfack_sfk/main.py").read_text(encoding="utf-8")
    assert "/api/proof-trade" in main
    assert "preuve démo refusée" in main
