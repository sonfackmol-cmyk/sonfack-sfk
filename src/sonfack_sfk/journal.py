"""Journal SQLite : trades, refus, état, preuves."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from sonfack_sfk.config import DATABASE_PATH, RUNTIME_DIR


class Journal:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path or DATABASE_PATH)
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_ms INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    qty REAL NOT NULL,
                    entry_price REAL NOT NULL,
                    exit_price REAL,
                    entry_quote REAL NOT NULL,
                    exit_quote REAL,
                    fees REAL NOT NULL,
                    pnl_net REAL,
                    opened_ms INTEGER NOT NULL,
                    closed_ms INTEGER,
                    reason TEXT,
                    proof INTEGER NOT NULL DEFAULT 0,
                    buy_order_id INTEGER,
                    sell_order_id INTEGER,
                    status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rejections (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts_ms INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    reason TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def log_event(self, kind: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO events (ts_ms, kind, payload) VALUES (?, ?, ?)",
                (int(time.time() * 1000), kind, json.dumps(payload, ensure_ascii=False)),
            )
            self._conn.commit()

    def log_rejection(self, symbol: str, agent: str, reason: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO rejections (ts_ms, symbol, agent, reason) VALUES (?, ?, ?, ?)",
                (int(time.time() * 1000), symbol, agent, reason),
            )
            self._conn.commit()

    def open_trade(self, row: dict[str, Any]) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO trades (
                    symbol, qty, entry_price, entry_quote, fees, opened_ms,
                    proof, buy_order_id, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
                """,
                (
                    row["symbol"],
                    row["qty"],
                    row["entry_price"],
                    row["entry_quote"],
                    row["fees"],
                    row["opened_ms"],
                    1 if row.get("proof") else 0,
                    row.get("buy_order_id"),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def close_trade(self, trade_id: int, row: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE trades SET
                    exit_price=?, exit_quote=?, fees=?, pnl_net=?, closed_ms=?,
                    reason=?, sell_order_id=?, status='CLOSED'
                WHERE id=?
                """,
                (
                    row["exit_price"],
                    row["exit_quote"],
                    row["fees"],
                    row["pnl_net"],
                    row["closed_ms"],
                    row["reason"],
                    row.get("sell_order_id"),
                    trade_id,
                ),
            )
            self._conn.commit()

    def set_kv(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)),
            )
            self._conn.commit()

    def get_kv(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        return json.loads(row["value"])

    def recent_trades(self, limit: int = 50, include_proof: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM trades"
        if not include_proof:
            sql += " WHERE proof=0"
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(sql, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def recent_rejections(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM rejections ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_events(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["payload"] = json.loads(item["payload"])
            out.append(item)
        return out

    def open_trades(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM trades WHERE status='OPEN' ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]
