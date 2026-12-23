"""Journal : trades, refus, état. Postgres si DATABASE_URL, sinon SQLite local."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

from sonfack_sfk.config import DATABASE_PATH, RUNTIME_DIR, database_url


class Journal:
    def __init__(self, path: Path | None = None, url: str | None = None) -> None:
        self._lock = threading.Lock()
        chosen = (url if url is not None else database_url()).strip()
        self.backend = "postgres" if chosen and path is None else "sqlite"
        self.url = chosen
        self.path = Path(path or DATABASE_PATH)
        self._conn: Any = None
        if self.backend == "postgres":
            self._connect_postgres()
        else:
            RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        self._init()

    def _connect_postgres(self) -> None:
        import psycopg
        from psycopg.rows import dict_row

        dsn = self.url
        if "sslmode=" not in dsn and "neon.tech" in dsn:
            dsn += ("&" if "?" in dsn else "?") + "sslmode=require"
        self._conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=False)

    def _reconnect_if_needed(self) -> None:
        if self.backend != "postgres":
            return
        if self._conn is None or self._conn.closed:
            self._connect_postgres()

    def ping(self) -> bool:
        with self._lock:
            self._reconnect_if_needed()
            cur = self._conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
        return True

    def _sql(self, sql: str) -> str:
        if self.backend == "postgres":
            return sql.replace("?", "%s")
        return sql

    def _init(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            if self.backend == "postgres":
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        id BIGSERIAL PRIMARY KEY,
                        ts_ms BIGINT NOT NULL,
                        kind TEXT NOT NULL,
                        payload TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS trades (
                        id BIGSERIAL PRIMARY KEY,
                        symbol TEXT NOT NULL,
                        qty DOUBLE PRECISION NOT NULL,
                        entry_price DOUBLE PRECISION NOT NULL,
                        exit_price DOUBLE PRECISION,
                        entry_quote DOUBLE PRECISION NOT NULL,
                        exit_quote DOUBLE PRECISION,
                        fees DOUBLE PRECISION NOT NULL,
                        pnl_net DOUBLE PRECISION,
                        opened_ms BIGINT NOT NULL,
                        closed_ms BIGINT,
                        reason TEXT,
                        proof INTEGER NOT NULL DEFAULT 0,
                        buy_order_id BIGINT,
                        sell_order_id BIGINT,
                        status TEXT NOT NULL,
                        setup TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS rejections (
                        id BIGSERIAL PRIMARY KEY,
                        ts_ms BIGINT NOT NULL,
                        symbol TEXT NOT NULL,
                        agent TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        rule TEXT NOT NULL DEFAULT '',
                        value TEXT NOT NULL DEFAULT '',
                        threshold TEXT NOT NULL DEFAULT ''
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kv (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS grok_decisions (
                        id BIGSERIAL PRIMARY KEY,
                        ts_ms BIGINT NOT NULL,
                        action TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        ok INTEGER NOT NULL,
                        detail TEXT NOT NULL
                    )
                    """
                )
            else:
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
                        status TEXT NOT NULL,
                        setup TEXT
                    );
                    CREATE TABLE IF NOT EXISTS rejections (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts_ms INTEGER NOT NULL,
                        symbol TEXT NOT NULL,
                        agent TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        rule TEXT NOT NULL DEFAULT '',
                        value TEXT NOT NULL DEFAULT '',
                        threshold TEXT NOT NULL DEFAULT ''
                    );
                    CREATE TABLE IF NOT EXISTS kv (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS grok_decisions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts_ms INTEGER NOT NULL,
                        action TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        ok INTEGER NOT NULL,
                        detail TEXT NOT NULL
                    );
                    """
                )
            self._conn.commit()
            self._ensure_setup_column()
            self._ensure_rejection_columns()

    def _ensure_setup_column(self) -> None:
        if self.backend == "postgres":
            self._conn.execute("ALTER TABLE trades ADD COLUMN IF NOT EXISTS setup TEXT")
            self._conn.commit()
            return
        cols = [row[1] for row in self._conn.execute("PRAGMA table_info(trades)").fetchall()]
        if "setup" not in cols:
            self._conn.execute("ALTER TABLE trades ADD COLUMN setup TEXT")
            self._conn.commit()

    def _ensure_rejection_columns(self) -> None:
        if self.backend == "postgres":
            for column in ("rule", "value", "threshold"):
                self._conn.execute(f"ALTER TABLE rejections ADD COLUMN IF NOT EXISTS {column} TEXT NOT NULL DEFAULT ''")
            self._conn.commit()
            return
        cols = [row[1] for row in self._conn.execute("PRAGMA table_info(rejections)").fetchall()]
        for column in ("rule", "value", "threshold"):
            if column not in cols:
                self._conn.execute(f"ALTER TABLE rejections ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        self._conn.commit()

    def log_event(self, kind: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                self._sql("INSERT INTO events (ts_ms, kind, payload) VALUES (?, ?, ?)"),
                (int(time.time() * 1000), kind, json.dumps(payload, ensure_ascii=False)),
            )
            self._conn.commit()

    def log_rejection(
        self,
        symbol: str,
        agent: str,
        reason: str,
        rule: str = "",
        value: str = "",
        threshold: str = "",
    ) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                self._sql(
                    """
                    INSERT INTO rejections (ts_ms, symbol, agent, reason, rule, value, threshold)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """
                ),
                (int(time.time() * 1000), symbol, agent, reason, rule or "", str(value or ""), str(threshold or "")),
            )
            self._conn.commit()

    def open_trade(self, row: dict[str, Any]) -> int:
        with self._lock:
            self._reconnect_if_needed()
            params = (
                row["symbol"],
                row["qty"],
                row["entry_price"],
                row["entry_quote"],
                row["fees"],
                row["opened_ms"],
                1 if row.get("proof") else 0,
                row.get("buy_order_id"),
                row.get("setup") or "",
            )
            if self.backend == "postgres":
                cur = self._conn.execute(
                    """
                    INSERT INTO trades (
                        symbol, qty, entry_price, entry_quote, fees, opened_ms,
                        proof, buy_order_id, setup, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'OPEN')
                    RETURNING id
                    """,
                    params,
                )
                trade_id = int(cur.fetchone()["id"])
            else:
                cur = self._conn.execute(
                    """
                    INSERT INTO trades (
                        symbol, qty, entry_price, entry_quote, fees, opened_ms,
                        proof, buy_order_id, setup, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
                    """,
                    params,
                )
                trade_id = int(cur.lastrowid)
            self._conn.commit()
            return trade_id

    def close_trade(self, trade_id: int, row: dict[str, Any]) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                self._sql(
                    """
                    UPDATE trades SET
                        exit_price=?, exit_quote=?, fees=?, pnl_net=?, closed_ms=?,
                        reason=?, sell_order_id=?, status='CLOSED'
                    WHERE id=?
                    """
                ),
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
            self._reconnect_if_needed()
            self._conn.execute(
                self._sql(
                    "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
                ),
                (key, json.dumps(value, ensure_ascii=False)),
            )
            self._conn.commit()

    def get_kv(self, key: str, default: Any = None) -> Any:
        with self._lock:
            self._reconnect_if_needed()
            row = self._conn.execute(self._sql("SELECT value FROM kv WHERE key=?"), (key,)).fetchone()
        if not row:
            return default
        value = row["value"] if isinstance(row, dict) else row["value"]
        return json.loads(value)

    def recent_trades(self, limit: int = 50, include_proof: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM trades"
        if not include_proof:
            sql += " WHERE proof=0"
        sql += " ORDER BY id DESC LIMIT ?"
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(self._sql(sql), (limit,)).fetchall()
        return [dict(r) for r in rows]

    def recent_rejections(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                self._sql("SELECT * FROM rejections ORDER BY id DESC LIMIT ?"), (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def rejection_counts(self) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                """
                SELECT agent, COALESCE(rule, '') AS rule, reason, COUNT(*) AS n
                FROM rejections
                GROUP BY agent, COALESCE(rule, ''), reason
                ORDER BY n DESC, agent
                """
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["count"] = int(item.pop("n"))
            out.append(item)
        return out

    def rejection_counts_by_rule(self) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                """
                SELECT agent, COALESCE(NULLIF(rule, ''), reason) AS rule, COUNT(*) AS n
                FROM rejections
                GROUP BY agent, COALESCE(NULLIF(rule, ''), reason)
                ORDER BY n DESC, agent
                """
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["count"] = int(item.pop("n"))
            out.append(item)
        return out

    def recent_events(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                self._sql("SELECT * FROM events ORDER BY id DESC LIMIT ?"), (limit,)
            ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["payload"] = json.loads(item["payload"])
            out.append(item)
        return out

    def log_grok_decision(
        self,
        action: str,
        symbol: str,
        reason: str,
        ok: bool,
        detail: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            self._reconnect_if_needed()
            self._conn.execute(
                self._sql(
                    """
                    INSERT INTO grok_decisions (ts_ms, action, symbol, reason, ok, detail)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """
                ),
                (
                    int(time.time() * 1000),
                    action,
                    symbol or "",
                    reason or "",
                    1 if ok else 0,
                    json.dumps(detail or {}, ensure_ascii=False),
                ),
            )
            self._conn.commit()

    def recent_grok_decisions(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                self._sql("SELECT * FROM grok_decisions ORDER BY id DESC LIMIT ?"),
                (limit,),
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            try:
                item["detail"] = json.loads(item.get("detail") or "{}")
            except json.JSONDecodeError:
                item["detail"] = {}
            item["ok"] = bool(item.get("ok"))
            out.append(item)
        return out

    def open_trades(self) -> list[dict[str, Any]]:
        with self._lock:
            self._reconnect_if_needed()
            rows = self._conn.execute(
                "SELECT * FROM trades WHERE status='OPEN' ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]
