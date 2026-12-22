from sonfack_sfk.journal import Journal


def test_sqlite_journal_persists_cash_and_trade(tmp_path):
    journal = Journal(tmp_path / "paper.sqlite")
    assert journal.backend == "sqlite"
    journal.set_kv("bot_cash", 100.0)
    trade_id = journal.open_trade(
        {
            "symbol": "DOGEUSDT",
            "qty": 10,
            "entry_price": 0.2,
            "entry_quote": 2.0,
            "fees": 0.002,
            "opened_ms": 1,
            "proof": False,
            "buy_order_id": 7,
            "setup": "C",
        }
    )
    journal.set_kv("positions", {"DOGEUSDT": {"qty": 10}})
    again = Journal(tmp_path / "paper.sqlite")
    assert again.get_kv("bot_cash") == 100.0
    assert again.open_trades()[0]["id"] == trade_id
    assert again.get_kv("positions")["DOGEUSDT"]["qty"] == 10
    assert again.open_trades()[0]["setup"] == "C"
    journal.log_rejection("PEPEUSDT", "FILTRE", "spread trop large", rule="spread", value="0.20", threshold="0.15")
    rows = journal.recent_rejections(1)
    assert rows[0]["rule"] == "spread"
    assert rows[0]["value"] == "0.20"
    assert rows[0]["threshold"] == "0.15"
    counts = journal.rejection_counts_by_rule()
    assert counts[0]["count"] == 1
    assert counts[0]["rule"] == "spread"
