"""Moteur 24/7 : flux, 8 agents, reprise, latence. Aucune IA dans la décision."""

from __future__ import annotations

import asyncio
import importlib
import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Optional

from sonfack_sfk.agents import fibonacci, filtre, marche, maitre, risque, scout, tendance

# Le paquet agents expose evaluate sous le nom « sortie ». Le moteur a besoin du module.
sortie = importlib.import_module("sonfack_sfk.agents.sortie")
from sonfack_sfk.agents.risque import RiskState, pause_after_close
from sonfack_sfk.agents.scout import rank_signals, volume_ratio
from sonfack_sfk.agents.fibonacci import compute_fib, tracking_done
from sonfack_sfk.candles import merge_series, upsert_candle
from sonfack_sfk.coin_state import (
    ACTIVE,
    ANNULE,
    ATTENTE_H,
    ATTENTE_REPLI,
    EN_POSITION,
    ENTREE,
    SIGNAL,
    TERMINE,
    CoinBook,
)
from sonfack_sfk.binance.public import PublicRest
from sonfack_sfk.binance.rest import DemoRest, parse_filters, round_step, round_tick
from sonfack_sfk.binance.streams import PublicStreams
from sonfack_sfk.binance.userstream import DemoUserStream
from sonfack_sfk.binance.ws_api import DemoWsApi
from sonfack_sfk.clock import kuwait_day_key, now_utc
from sonfack_sfk.config import (
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    DATA_MAX_AGE_SECONDS,
    DEMO_PROOF_TRADE_QUOTE_USDT,
    EXIT_MAX_HOLD_SECONDS,
    FEE_RATE,
    BTC_CONTEXT_SYMBOL,
    GROK_MAX_HOLD_SECONDS,
    GROK_MAX_USDT,
    GROK_SL_PCT,
    GROK_TP_PCT,
    KLINE_BOOTSTRAP,
    POSITION_SIZE_USDT,
    PROOF_TRADE_QUOTE_USDT,
    assert_demo_only,
    binance_credentials,
    execution_mode,
    strategy_label,
    strategy_mode,
    zone_label,
)
from sonfack_sfk.agents.filtre import ask_liquidity_usdt
from sonfack_sfk.agents.risque import evaluate_grok as risque_grok
from sonfack_sfk.candles import closed_only
from sonfack_sfk.indicators import ema, pct_change, rsi
from sonfack_sfk.journal import Journal
from sonfack_sfk.models import BookTop, Candle, MarketSnapshot, Position, Signal
from sonfack_sfk.pairs import load_meme_list, needs_daily_check, verify_against_exchange
from sonfack_sfk.paper import (
    PaperFillError,
    simulate_grok_buy,
    simulate_grok_sell,
    simulate_market_buy,
    simulate_market_sell,
)
from sonfack_sfk.push import broadcast
from sonfack_sfk.telegram import TelegramAlerter

log = logging.getLogger("sonfack.engine")

AGENT_LABELS = {
    "scout": "Scout",
    "filtre": "Filtre",
    "marche": "Marché",
    "tendance": "Tendance",
    "fibonacci": "Fibonacci",
    "risque": "Risque",
    "sortie": "Sortie",
    "maitre": "Maître",
}


def _now_ms() -> int:
    return int(time.time() * 1000)


class Engine:
    def __init__(self) -> None:
        assert_demo_only()
        self.execution_mode = execution_mode()
        self.strategy_mode = strategy_mode()
        self.paper = self.execution_mode == "PAPER"
        # Données de marché : toujours le marché réel public, jamais le carnet démo.
        self.market = PublicRest()
        self.rest = self.market if self.paper else DemoRest()
        self.ws_api = DemoWsApi()
        self.journal = Journal()
        self.telegram = TelegramAlerter()
        self.telegram.on_alert = self._push_alert
        self.last_heartbeat_ms = 0
        self.streams = PublicStreams(self._on_market)
        self.userstream = DemoUserStream(self.rest, self._on_user) if not self.paper else None
        self._exit_busy: set[str] = set()
        self._track_busy: set[str] = set()
        self._closed_m1: dict[str, set[int]] = {}
        self._depth_ms: dict[str, int] = {}
        self._paper_order_seq = int(self.journal.get_kv("paper_order_seq", 1))
        self.symbols: list[str] = []
        self.exchange_symbols: dict[str, dict[str, Any]] = {}
        self.filters: dict[str, dict[str, float]] = {}
        self.markets: dict[str, MarketSnapshot] = {}
        self.pending_signals: dict[str, Signal] = {}
        self.coins = CoinBook()
        self.positions: dict[str, Position] = {}
        self.pending_buys: set[str] = set()
        self.trade_ids: dict[str, int] = {}
        self.bot_cash = float(self.journal.get_kv("bot_cash", BOT_CAPITAL_USDT))
        self.daily_pnl = float(self.journal.get_kv("daily_pnl", 0.0))
        self.day_key = str(self.journal.get_kv("day_key", kuwait_day_key()))
        self.consecutive_losses = int(self.journal.get_kv("consecutive_losses", 0))
        self.pause_until_ms = int(self.journal.get_kv("pause_until_ms", 0))
        self.stopped_until_next_day = bool(self.journal.get_kv("stopped_until_next_day", False))
        self.target_reached = bool(self.journal.get_kv("target_reached", False))
        self.buys_halted = bool(self.journal.get_kv("buys_halted", False))
        self.last_latency_ms = 0.0
        self.last_decision_ms = 0
        self.agent_status: dict[str, dict[str, Any]] = {
            key: {"label": label, "state": "veille", "detail": "en attente", "pulse": 0}
            for key, label in AGENT_LABELS.items()
        }
        self.scan_rows: list[dict[str, Any]] = []
        self.started = False
        self.demo_ok = False
        self.market_ok = False
        self.last_error = ""
        self.keys_present = all(binance_credentials())
        if self.journal.get_kv("bot_cash") is None:
            self.journal.set_kv("bot_cash", BOT_CAPITAL_USDT)
            self.bot_cash = BOT_CAPITAL_USDT
        self._lock = asyncio.Lock()
        self._bg: list[asyncio.Task] = []
        self.events: deque[dict[str, Any]] = deque(maxlen=120)

    def snapshot(self) -> dict[str, Any]:
        positions = []
        equity = self.bot_cash
        for pos in self.positions.values():
            last = self.markets.get(pos.symbol).last_price if pos.symbol in self.markets else pos.entry_price
            mtm = pos.remaining_qty * last
            equity += mtm
            positions.append(
                {
                    "symbol": pos.symbol,
                    "qty": pos.remaining_qty,
                    "entry": pos.entry_price,
                    "last": last,
                    "tp": pos.tp_price,
                    "sl": pos.sl_price,
                    "opened_ms": pos.opened_ms,
                    "pnl_pct": ((last / pos.entry_price) - 1.0) * 100.0 if pos.entry_price else 0.0,
                    "proof": pos.proof,
                    "sl_moved": pos.sl_moved,
                    "setup": pos.setup,
                }
            )
        charts = {}
        tracked = list(self.pending_signals) or list(self.markets)[:8]
        for symbol in tracked[:8]:
            snap = self.markets.get(symbol)
            if snap is None:
                continue
            fib = None
            signal = self.pending_signals.get(symbol)
            if signal is not None:
                fib = compute_fib(signal, snap.candles_m1, live_price=snap.last_price).as_dict()
            charts[symbol] = {
                "closes": [c.close for c in snap.candles_m1[-60:]],
                "fib": fib,
            }
        focus = self._focus_chart()
        return {
            "name": "SONFACK SFK",
            "mode": "DEMO",
            "execution_mode": self.execution_mode,
            "strategy_mode": self.strategy_mode,
            "badge": "MODE DÉMO VIRTUEL – 100 USDT" if self.paper else "",
            "market_data": "binance-public",
            "setup_actif": strategy_label(),
            "grok_decisions": self.journal.recent_grok_decisions(20),
            "zone": zone_label(),
            "coins": self._coin_rows(),
            "live_locked": True,
            "bot_cash": round(self.bot_cash, 4),
            "bot_equity": round(equity, 4),
            "capital": BOT_CAPITAL_USDT,
            "daily_pnl": round(self.daily_pnl, 4),
            "daily_target": DAILY_TARGET_USDT,
            "positions": positions,
            "trades": self.journal.recent_trades(40),
            "rejections": self.journal.recent_rejections(60),
            "rejection_counts": self.journal.rejection_counts_by_rule(),
            "proof_trade": self.journal.get_kv("proof_trade"),
            "agents": self.agent_status,
            "scan": self.scan_rows,
            "charts": charts,
            "focus_chart": focus,
            "latency_ms": round(self.last_latency_ms, 2),
            "buys_halted": self.buys_halted,
            "pause_until_ms": self.pause_until_ms,
            "stopped_until_next_day": self.stopped_until_next_day,
            "target_reached": self.target_reached,
            "streams_connected": self.streams.connected or ((not self.paper) and (not self.demo_ok) and bool(self.scan_rows)),
            "demo_ok": self.demo_ok or (self.paper and self.market_ok),
            "market_ok": self.market_ok,
            "keys_present": self.keys_present,
            "last_error": self.last_error,
            "day_key": self.day_key,
            "events": list(self.events)[:40],
            "symbols": self.symbols,
            "started": self.started,
        }

    def health(self) -> dict[str, Any]:
        now = _now_ms()
        newest = 0
        for snap in self.markets.values():
            if snap.last_event_ms > newest:
                newest = snap.last_event_ms
        age_s = (now - newest) / 1000.0 if newest else None
        streams_ok = self.streams.connected or ((not self.paper) and (not self.demo_ok) and bool(self.scan_rows))
        fresh = age_s is not None and age_s <= 30
        db_ok = True
        try:
            self.journal.ping()
        except Exception:
            db_ok = False
        ok = bool(self.started and streams_ok and fresh and db_ok)
        return {
            "ok": ok,
            "mode": "DEMO",
            "execution_mode": self.execution_mode,
            "strategy_mode": self.strategy_mode,
            "badge": "MODE DÉMO VIRTUEL – 100 USDT" if self.paper else "",
            "name": "SONFACK SFK",
            "started": self.started,
            "demo_ok": self.demo_ok or (self.paper and self.market_ok),
            "market_ok": self.market_ok,
            "streams_connected": streams_ok,
            "data_age_s": None if age_s is None else round(age_s, 2),
            "keys_present": self.keys_present,
            "db_ok": db_ok,
            "live_locked": True,
        }

    def _push_alert(self, text: str) -> None:
        broadcast(self.journal, "SONFACK SFK", text)

    async def start(self) -> None:
        if self.started:
            return
        self.started = True
        self._reset_day_if_needed()
        self._persist_risk()
        try:
            await self.market.ping()
            self.demo_ok = True
            self.market_ok = True
        except Exception as exc:  # noqa: BLE001
            self.demo_ok = False
            self.market_ok = False
            label = "Données publiques Binance injoignables"
            self.last_error = f"{label}: {exc}"
            log.error(self.last_error)
            await self.telegram.send(f"SONFACK SFK — erreur: {self.last_error}")
        await self._refresh_universe()
        await self._bootstrap_history()
        await self._recover_positions()
        if self.demo_ok:
            self.streams.set_streams(self._market_streams())
            await self.streams.start()
        else:
            self._bg.append(asyncio.create_task(self._retry_public_market()))
        if (not self.paper) and self.keys_present:
            try:
                await self.ws_api.connect()
                await self.userstream.start()
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"Connexion ordres démo: {exc}"
                log.error(self.last_error)
        self._bg.append(asyncio.create_task(self._housekeeping()))
        if self.paper:
            self._note("moteur", {"msg": "SONFACK SFK démarré en MODE DÉMO VIRTUEL – 100 USDT"})
            await self.telegram.send(
                "SONFACK SFK démarré — MODE DÉMO VIRTUEL – 100 USDT, données Binance publiques, aucun ordre réel."
            )
        else:
            self._note("moteur", {"msg": "SONFACK SFK démarré en mode DEMO"})
            await self.telegram.send("SONFACK SFK démarré — Binance Spot DEMO, capital bot 100 USDT.")

    async def stop_engine(self) -> None:
        await self.streams.stop()
        if self.userstream is not None:
            await self.userstream.stop()
        if not self.paper:
            await self.ws_api.close()
        await self.market.close()
        if self.rest is not self.market:
            await self.rest.close()

    def _market_streams(self) -> list[str]:
        streams: list[str] = []
        for symbol in self.symbols:
            low = symbol.lower()
            streams.extend(
                [
                    f"{low}@kline_1m",
                    f"{low}@kline_5m",
                    f"{low}@kline_15m",
                    f"{low}@kline_1h",
                    f"{low}@bookTicker",
                    f"{low}@aggTrade",
                ]
            )
        streams.extend(
            [
                "btcusdt@kline_1m",
                "btcusdt@kline_15m",
                "btcusdt@kline_1h",
                "btcusdt@bookTicker",
                "btcusdt@aggTrade",
            ]
        )
        return streams

    async def _retry_public_market(self) -> None:
        while not self.market_ok:
            await asyncio.sleep(5)
            try:
                await self.market.ping()
                self.market_ok = True
                self.demo_ok = True
                self.last_error = ""
                await self._refresh_universe()
                await self._bootstrap_history()
                self.streams.set_streams(self._market_streams())
                await self.streams.start()
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"Données publiques Binance injoignables: {exc}"

    async def halt_and_flatten(self) -> None:
        self.buys_halted = True
        self._persist_risk()
        self._note("stop", {"msg": "STOP: plus d'achat, liquidation des positions"})
        await self.telegram.send("SONFACK SFK — STOP: plus d'achat, liquidation des positions.")
        for symbol in list(self.positions):
            await self._market_sell(symbol, "STOP manuel, liquidation")

    async def resume_buying(self) -> None:
        if self.stopped_until_next_day or self.target_reached:
            return
        self.buys_halted = False
        self._persist_risk()
        self._note("reprise", {"msg": "Achats réactivés"})

    async def proof_trade(self, symbol: str = "DOGEUSDT") -> dict[str, Any]:
        """Achat puis vente TEST. En papier : 20 USDT sur le carnet réel. Compte démo : seulement avec clés."""
        if not self.paper and not self.keys_present:
            raise RuntimeError("Clés API démo absentes : preuve démo refusée, aucun ordre envoyé")
        if symbol in self.positions:
            raise RuntimeError("Position déjà ouverte")
        if symbol not in self.markets and symbol not in self.symbols:
            raise RuntimeError(f"{symbol}: paire absente du marché suivi")
        started = _now_ms()
        quote = PROOF_TRADE_QUOTE_USDT if self.paper else DEMO_PROOF_TRADE_QUOTE_USDT
        buy = await self._buy(symbol, quote=quote, proof=True, setup="PREUVE")
        pos = self.positions.get(symbol)
        buy_order_id = pos.order_id if pos else None
        buy_fills = (buy.get("buy") or {}).get("fills") if isinstance(buy.get("buy"), dict) else buy.get("buy")
        sell_reason = "preuve papier : vente test sur carnet réel" if self.paper else "preuve démo : vente test"
        await self._market_sell(symbol, sell_reason)
        closed = None
        for row in self.journal.recent_trades(10):
            if row.get("symbol") == symbol and row.get("proof"):
                closed = row
                break
        proof = {
            "ok": closed is not None and closed.get("status") == "CLOSED",
            "mode": "PAPER" if self.paper else "DEMO_ACCOUNT",
            "market_data": "binance-public",
            "quote_usdt": quote,
            "symbol": symbol,
            "started_ms": started,
            "finished_ms": _now_ms(),
            "buy_order_id": buy_order_id or (closed or {}).get("buy_order_id"),
            "sell_order_id": (closed or {}).get("sell_order_id"),
            "buy_fills": buy_fills,
            "entry_price": (closed or {}).get("entry_price"),
            "exit_price": (closed or {}).get("exit_price"),
            "qty": (closed or {}).get("qty"),
            "fees": (closed or {}).get("fees"),
            "opened_ms": (closed or {}).get("opened_ms"),
            "closed_ms": (closed or {}).get("closed_ms"),
            "pnl_net": (closed or {}).get("pnl_net"),
            "trade": closed,
        }
        self.journal.set_kv("proof_trade", proof)
        self.journal.log_event("preuve", proof)
        return proof

    def _grok_refuse(self, action: str, symbol: str, reason: str, rule: str = "") -> dict[str, Any]:
        payload = {"ok": False, "error": reason, "rule": rule, "symbol": symbol, "action": action}
        self.journal.log_grok_decision(action, symbol, reason, False, payload)
        return payload

    def _meme_share_down(self, horizon: str) -> Optional[float]:
        down = 0
        known = 0
        for symbol in self.symbols:
            snap = self.markets.get(symbol)
            if snap is None or snap.last_price <= 0:
                continue
            closed_m1 = closed_only(snap.candles_m1)
            if horizon == "15m":
                base = closed_m1[-16].close if len(closed_m1) >= 16 else None
            else:
                base = closed_m1[-61].close if len(closed_m1) >= 61 else None
            change = pct_change(snap.last_price, base) if base else None
            if change is None:
                continue
            known += 1
            if change < -2.0:
                down += 1
        if known == 0:
            return None
        return round(down / known, 4)

    def _grok_context(self) -> dict[str, Any]:
        snap = self.markets.get(BTC_CONTEXT_SYMBOL)
        last = snap.last_price if snap else None
        closed_m1 = closed_only(snap.candles_m1) if snap else []
        change_15 = pct_change(last, closed_m1[-16].close) if last and len(closed_m1) >= 16 else None
        change_1h = pct_change(last, closed_m1[-61].close) if last and len(closed_m1) >= 61 else None
        change_4h = pct_change(last, closed_m1[-241].close) if last and len(closed_m1) >= 241 else None
        if change_4h is None and last and snap is not None:
            closed_m15 = closed_only(snap.candles_m15)
            if len(closed_m15) >= 17:
                change_4h = pct_change(last, closed_m15[-17].close)
        return {
            "btc": {
                "symbol": BTC_CONTEXT_SYMBOL,
                "last_price": last,
                "change_15m_pct": None if change_15 is None else round(change_15, 4),
                "change_1h_pct": None if change_1h is None else round(change_1h, 4),
                "change_4h_pct": None if change_4h is None else round(change_4h, 4),
                "tradable": False,
            },
            "meme_share_down_2pct_15m": self._meme_share_down("15m"),
            "meme_share_down_2pct_1h": self._meme_share_down("1h"),
        }

    def grok_market(self) -> dict[str, Any]:
        now = _now_ms()
        symbols = []
        for symbol in self.symbols:
            snap = self.markets.get(symbol)
            if snap is None:
                continue
            closed_m1 = closed_only(snap.candles_m1)
            closed_m5 = closed_only(snap.candles_m5)
            closed_m15 = closed_only(snap.candles_m15)
            closes_m5 = [c.close for c in closed_m5]
            closes_m15 = [c.close for c in closed_m15]
            closed_h1 = closed_only(snap.candles_h1)
            closes_h1 = [c.close for c in closed_h1]
            last = snap.last_price
            age = (now - snap.last_event_ms) / 1000.0 if snap.last_event_ms else None
            spread = snap.book.spread_pct if snap.book else None
            price_ref = snap.book.ask if snap.book and snap.book.ask else last
            change_15 = pct_change(last, closed_m1[-16].close) if last > 0 and len(closed_m1) >= 16 else None
            change_1h = pct_change(last, closed_m1[-61].close) if last > 0 and len(closed_m1) >= 61 else None
            change_4h = pct_change(last, closed_m1[-241].close) if last > 0 and len(closed_m1) >= 241 else None
            if change_4h is None and last > 0 and len(closed_m15) >= 17:
                change_4h = pct_change(last, closed_m15[-17].close)
            symbols.append(
                {
                    "symbol": symbol,
                    "last_price": last,
                    "data_age_s": None if age is None else round(age, 3),
                    "quote_volume_24h": snap.quote_volume_24h,
                    "spread_pct": None if spread is None else round(spread, 6),
                    "asks_within_0_5_pct_usdt": round(ask_liquidity_usdt(snap.asks, price_ref), 4),
                    "change_15m_pct": None if change_15 is None else round(change_15, 4),
                    "change_1h_pct": None if change_1h is None else round(change_1h, 4),
                    "change_4h_pct": None if change_4h is None else round(change_4h, 4),
                    "ema9_m5": ema(closes_m5, 9),
                    "ema21_m5": ema(closes_m5, 21),
                    "ema50_m15": ema(closes_m15, 50),
                    "ema20_m15": ema(closes_m15, 20),
                    "rsi14_m5": rsi(closes_m5, 14),
                    "rsi14_m15": rsi(closes_m15, 14),
                    "ema20_h1": ema(closes_h1, 20),
                    "ema50_h1": ema(closes_h1, 50),
                    "m15": [[c.open, c.high, c.low, c.close, c.volume] for c in closed_m15[-20:]],
                    "h1": [[c.open, c.high, c.low, c.close, c.volume] for c in closed_h1[-24:]],
                }
            )
        positions = []
        for pos in self.positions.values():
            snap = self.markets.get(pos.symbol)
            current = snap.last_price if snap and snap.last_price else pos.entry_price
            unrealized = pos.remaining_qty * current - pos.entry_quote - pos.entry_fee
            positions.append(
                {
                    "symbol": pos.symbol,
                    "qty": pos.remaining_qty,
                    "entry": pos.entry_price,
                    "current_price": current,
                    "unrealized_pnl": round(unrealized, 6),
                    "tp": pos.tp_price,
                    "sl": pos.sl_price,
                    "age_s": round((now - pos.opened_ms) / 1000.0, 3),
                }
            )
        return {
            "ok": True,
            "strategy_mode": self.strategy_mode,
            "execution_mode": self.execution_mode,
            "market_data": "binance-public",
            "symbols": symbols,
            "context": self._grok_context(),
            "account": {
                "cash": round(self.bot_cash, 6),
                "positions": positions,
                "daily_pnl": round(self.daily_pnl, 6),
                "buys_halted": self.buys_halted,
                "pause_until_ms": self.pause_until_ms,
                "stopped_until_next_day": self.stopped_until_next_day,
                "target_reached": self.target_reached,
                "consecutive_losses": self.consecutive_losses,
            },
        }

    async def grok_buy(
        self,
        symbol: str,
        usdt: float,
        tp_pct: Optional[float] = None,
        sl_pct: Optional[float] = None,
        reason: str = "",
    ) -> dict[str, Any]:
        symbol = (symbol or "").upper().strip()
        reason = (reason or "").strip() or "achat GROK"
        if self.strategy_mode != "GROK":
            return self._grok_refuse("buy", symbol, "STRATEGY_MODE n'est pas GROK", "mode")
        if not self.paper:
            return self._grok_refuse("buy", symbol, "GROK exécute seulement en PAPER", "paper")
        if symbol == BTC_CONTEXT_SYMBOL or symbol not in self.symbols:
            return self._grok_refuse("buy", symbol, f"{symbol}: paire absente des meme coins suivis", "symbole")
        try:
            stake = float(usdt)
        except (TypeError, ValueError):
            return self._grok_refuse("buy", symbol, "usdt invalide", "usdt")
        if stake > GROK_MAX_USDT + 1e-12:
            return self._grok_refuse("buy", symbol, "usdt > 20", "20 USDT max")
        if stake <= 0:
            return self._grok_refuse("buy", symbol, "usdt doit être positif", "usdt")
        tp = GROK_TP_PCT if tp_pct is None else float(tp_pct)
        sl = GROK_SL_PCT if sl_pct is None else float(sl_pct)
        if tp <= 0 or sl <= 0:
            return self._grok_refuse("buy", symbol, "tp_pct et sl_pct doivent être positifs", "tp/sl")
        # Rafraîchir le carnet public avant de mesurer l'âge.
        try:
            book = await self.market.book_ticker(symbol)
            snap = self.markets.setdefault(symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0))
            snap.book = BookTop(
                bid=float(book.get("bidPrice") or 0),
                ask=float(book.get("askPrice") or 0),
                bid_qty=float(book.get("bidQty") or 0),
                ask_qty=float(book.get("askQty") or 0),
                ts_ms=_now_ms(),
            )
            if snap.book.ask > 0:
                snap.last_price = snap.book.ask
            snap.last_event_ms = _now_ms()
        except Exception as exc:  # noqa: BLE001
            snap = self.markets.get(symbol)
            age = 999.0 if snap is None or not snap.last_event_ms else (_now_ms() - snap.last_event_ms) / 1000.0
            if age > DATA_MAX_AGE_SECONDS:
                return self._grok_refuse("buy", symbol, f"donnée de plus de 3 s ({age:.2f})", "donnée de plus de 3 s")
            return self._grok_refuse("buy", symbol, f"carnet public indisponible: {exc}", "carnet")
        age = (_now_ms() - snap.last_event_ms) / 1000.0 if snap.last_event_ms else 999.0
        risk_state = RiskState(
            open_symbols=list(self.positions),
            bot_cash_usdt=self.bot_cash,
            daily_pnl_net=self.daily_pnl,
            consecutive_losses=self.consecutive_losses,
            pause_until_ms=self.pause_until_ms,
            stopped_until_next_day=self.stopped_until_next_day,
            target_reached=self.target_reached,
            now_ms=_now_ms(),
        )
        v_risque = risque_grok(symbol, risk_state, stake)
        maitre_agent = importlib.import_module("sonfack_sfk.agents.maitre")
        v_maitre = maitre_agent.evaluate_grok(
            symbol,
            risque=v_risque,
            bot_cash_usdt=self.bot_cash,
            stake_usdt=stake,
            already_in_position=symbol in self.positions,
            pending_buy=symbol in self.pending_buys,
            data_age_seconds=age,
            buys_halted=self.buys_halted,
        )
        self._pulse("maitre", "oui" if v_maitre.yes else "refus", v_maitre.reason)
        if not v_maitre.yes:
            return self._grok_refuse("buy", symbol, v_maitre.reason, v_maitre.rule)
        try:
            bought = await self._buy(
                symbol,
                quote=stake,
                proof=False,
                setup="GROK",
                tp_pct=tp,
                sl_pct=sl,
                max_hold_seconds=GROK_MAX_HOLD_SECONDS,
            )
        except Exception as exc:  # noqa: BLE001
            return self._grok_refuse("buy", symbol, f"achat non exécuté: {exc}", "achat marché")
        pos = self.positions.get(symbol)
        if self.coins.get(symbol) != EN_POSITION:
            self.coins.restore(symbol, EN_POSITION)
        result = {
            "ok": True,
            "action": "buy",
            "symbol": symbol,
            "usdt": stake,
            "qty": None if pos is None else pos.qty,
            "entry_price": None if pos is None else pos.entry_price,
            "entry_quote": None if pos is None else pos.entry_quote,
            "fee": None if pos is None else pos.entry_fee,
            "tp_pct": tp,
            "sl_pct": sl,
            "tp_price": None if pos is None else pos.tp_price,
            "sl_price": None if pos is None else pos.sl_price,
            "reason": reason,
            "buy": bought.get("buy") if isinstance(bought, dict) else bought,
        }
        self.journal.log_grok_decision("buy", symbol, reason, True, result)
        self.journal.log_event("grok", {"action": "buy", "symbol": symbol, "reason": reason})
        return result

    async def grok_sell(self, symbol: str, reason: str = "") -> dict[str, Any]:
        symbol = (symbol or "").upper().strip()
        reason = (reason or "").strip() or "vente GROK"
        if self.strategy_mode != "GROK":
            return self._grok_refuse("sell", symbol, "STRATEGY_MODE n'est pas GROK", "mode")
        if not self.paper:
            return self._grok_refuse("sell", symbol, "GROK exécute seulement en PAPER", "paper")
        if symbol not in self.positions:
            return self._grok_refuse("sell", symbol, f"{symbol}: aucune position ouverte", "position")
        # Seul l'agent 7 vend. L'API demande la vente au marché, la sortie l'exécute.
        self._pulse("sortie", "market_sell", f"{symbol}: vente GROK demandée")
        await self._market_sell(symbol, f"GROK: {reason}")
        closed = None
        for row in self.journal.recent_trades(8):
            if row.get("symbol") == symbol and row.get("status") == "CLOSED":
                closed = row
                break
        ok = symbol not in self.positions and closed is not None
        result = {
            "ok": ok,
            "action": "sell",
            "symbol": symbol,
            "reason": reason,
            "trade": closed,
            "error": None if ok else (self.last_error or "vente non terminée"),
        }
        self.journal.log_grok_decision("sell", symbol, reason, ok, result)
        self.journal.log_event("grok", {"action": "sell", "symbol": symbol, "reason": reason})
        return result

    def grok_note(self, text: str) -> dict[str, Any]:
        text = (text or "").strip()
        if not text:
            return self._grok_refuse("note", "", "texte vide", "note")
        result = {"ok": True, "action": "note", "symbol": "", "reason": text}
        self.journal.log_grok_decision("note", "", text, True, result)
        self.journal.log_event("grok", {"action": "note", "reason": text})
        return result

    async def _public_get(self, path: str, params: dict | None = None):
        """Données publiques Binance pour l'affichage si la démo est géo-bloquée."""
        import aiohttp

        url = f"https://data-api.binance.vision/api{path}"
        timeout = aiohttp.ClientTimeout(total=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, params=params) as resp:
                data = await resp.json(content_type=None)
                if resp.status >= 400:
                    raise RuntimeError(f"vision {path} HTTP {resp.status}: {data}")
                return data

    async def _refresh_universe(self) -> None:
        try:
            info = await self.market.exchange_info() if self.market_ok else await self._public_get("/v3/exchangeInfo")
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            data = load_meme_list()
            self.symbols = list(data.get("symbols", []))
            return
        mapping = {s["symbol"]: s for s in info.get("symbols", [])}
        self.exchange_symbols = mapping
        data = load_meme_list()
        today = now_utc().strftime("%Y-%m-%d")
        if needs_daily_check(data, today):
            data = verify_against_exchange(mapping)
        self.symbols = [s for s in data.get("symbols", []) if s in mapping]
        keep = set(self.symbols)
        self.exchange_symbols = {symbol: mapping[symbol] for symbol in keep if symbol in mapping}
        mapping = self.exchange_symbols
        for symbol in self.symbols:
            self.filters[symbol] = parse_filters(mapping[symbol])
            status = mapping[symbol].get("status", "TRADING")
            self.markets.setdefault(
                symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0, status=status)
            )
            self.markets[symbol].status = status

    async def _bootstrap_history(self) -> None:
        symbols = list(self.symbols)
        sem = asyncio.Semaphore(8)

        async def load(symbol: str) -> None:
            async with sem:
                try:
                    m1 = await self.market.klines(symbol, "1m", KLINE_BOOTSTRAP)
                    m5 = await self.market.klines(symbol, "5m", KLINE_BOOTSTRAP)
                    m15 = await self.market.klines(symbol, "15m", KLINE_BOOTSTRAP)
                    h1 = await self.market.klines(symbol, "1h", KLINE_BOOTSTRAP)
                    t24 = await self.market.ticker_24h(symbol)
                    depth = await self.market.depth(symbol, 50)
                    book = await self.market.book_ticker(symbol)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Historique %s: %s", symbol, exc)
                    return
                snap = self.markets.setdefault(
                    symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0)
                )
                snap.candles_m1 = merge_series(snap.candles_m1, m1)
                snap.candles_m5 = merge_series(snap.candles_m5, m5)
                snap.candles_m15 = merge_series(snap.candles_m15, m15)
                snap.candles_h1 = merge_series(snap.candles_h1, h1)
                closed_m1 = closed_only(snap.candles_m1)
                seen = self._closed_m1.setdefault(symbol, set())
                for candle in closed_m1:
                    seen.add(candle.open_time)
                snap.last_price = snap.candles_m1[-1].close if snap.candles_m1 else 0.0
                snap.last_event_ms = _now_ms()
                snap.quote_volume_24h = float(t24.get("quoteVolume", 0.0))
                snap.price_15m_ago = closed_m1[-16].close if len(closed_m1) >= 16 else None
                snap.asks = [(float(p), float(q)) for p, q in depth.get("asks", [])]
                snap.book = BookTop(
                    bid=float(book["bidPrice"]),
                    ask=float(book["askPrice"]),
                    bid_qty=float(book.get("bidQty", 0)),
                    ask_qty=float(book.get("askQty", 0)),
                    ts_ms=_now_ms(),
                )

        await asyncio.gather(*(load(s) for s in symbols))
        await self._bootstrap_btc_context()

    async def _bootstrap_btc_context(self) -> None:
        """BTC sert seulement de contexte. Il n'entre jamais dans la liste tradable."""
        symbol = BTC_CONTEXT_SYMBOL
        try:
            m1 = await self.market.klines(symbol, "1m", 300)
            m15 = await self.market.klines(symbol, "15m", KLINE_BOOTSTRAP)
            h1 = await self.market.klines(symbol, "1h", KLINE_BOOTSTRAP)
            book = await self.market.book_ticker(symbol)
        except Exception as exc:  # noqa: BLE001
            log.warning("Contexte BTC: %s", exc)
            return
        snap = self.markets.setdefault(symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0))
        snap.candles_m1 = merge_series(snap.candles_m1, m1)
        snap.candles_m15 = merge_series(snap.candles_m15, m15)
        snap.candles_h1 = merge_series(snap.candles_h1, h1)
        snap.book = BookTop(
            bid=float(book["bidPrice"]),
            ask=float(book["askPrice"]),
            bid_qty=float(book.get("bidQty", 0)),
            ask_qty=float(book.get("askQty", 0)),
            ts_ms=_now_ms(),
        )
        snap.last_price = snap.book.mid or (snap.candles_m1[-1].close if snap.candles_m1 else 0.0)
        snap.last_event_ms = _now_ms()

    async def _recover_positions(self) -> None:
        if self.paper:
            self._recover_paper_positions()
            return
        if not self.keys_present:
            return
        try:
            account = await self.rest.account()
            open_orders = await self.rest.open_orders()
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"Reprise impossible: {exc}"
            await self.telegram.send(f"SONFACK SFK — erreur reprise: {exc}")
            return
        bals = {b["asset"]: b for b in account.get("balances", [])}
        saved = self.journal.get_kv("positions", {})
        for symbol, raw in (saved or {}).items():
            base = symbol.replace("USDT", "")
            free = float(bals.get(base, {}).get("free", 0)) + float(bals.get(base, {}).get("locked", 0))
            if free <= 0:
                continue
            pos = Position(
                symbol=symbol,
                qty=float(raw["qty"]),
                entry_price=float(raw["entry_price"]),
                entry_quote=float(raw["entry_quote"]),
                entry_fee=float(raw["entry_fee"]),
                opened_ms=int(raw["opened_ms"]),
                order_id=raw.get("order_id"),
                remaining_qty=min(float(raw.get("remaining_qty", raw["qty"])), free),
                proof=bool(raw.get("proof")),
                tp_price=float(raw.get("tp_price", 0)),
                sl_price=float(raw.get("sl_price", 0)),
                sl_moved=bool(raw.get("sl_moved")),
                oco_list_id=raw.get("oco_list_id"),
                setup=str(raw.get("setup") or ""),
            )
            self.positions[symbol] = pos
            self.coins.restore(symbol, EN_POSITION)
        # Recolle les OCO encore ouverts
        lists = defaultdict(list)
        for order in open_orders:
            if order.get("orderListId", -1) != -1:
                lists[order["symbol"]].append(order)
        for symbol, orders in lists.items():
            if symbol in self.positions and orders:
                self.positions[symbol].oco_list_id = int(orders[0]["orderListId"])
        self._note("reprise", {"positions": list(self.positions)})
        if self.positions:
            await self.telegram.send(
                f"SONFACK SFK — reprise après coupure: {', '.join(self.positions)}"
            )

    def _recover_paper_positions(self) -> None:
        saved = self.journal.get_kv("positions", {}) or {}
        open_rows = {row["symbol"]: row for row in self.journal.open_trades()}
        symbols = set(saved) | set(open_rows)
        for symbol in symbols:
            raw = saved.get(symbol) or {}
            row = open_rows.get(symbol) or {}
            qty = float(raw.get("qty") or row.get("qty") or 0)
            if qty <= 0:
                continue
            pos = Position(
                symbol=symbol,
                qty=qty,
                entry_price=float(raw.get("entry_price") or row.get("entry_price") or 0),
                entry_quote=float(raw.get("entry_quote") or row.get("entry_quote") or 0),
                entry_fee=float(raw.get("entry_fee") or row.get("fees") or 0),
                opened_ms=int(raw.get("opened_ms") or row.get("opened_ms") or _now_ms()),
                order_id=raw.get("order_id") or row.get("buy_order_id"),
                remaining_qty=float(raw.get("remaining_qty") or qty),
                proof=bool(raw.get("proof") or row.get("proof")),
                tp_price=float(raw.get("tp_price") or 0),
                sl_price=float(raw.get("sl_price") or 0),
                sl_moved=bool(raw.get("sl_moved")),
                oco_list_id=raw.get("oco_list_id") or 1,
                setup=str(raw.get("setup") or ""),
                tp_pct=float(raw.get("tp_pct") or 2.7),
                sl_pct=float(raw.get("sl_pct") or 1.5),
                max_hold_seconds=int(raw.get("max_hold_seconds") or (GROK_MAX_HOLD_SECONDS if str(raw.get("setup") or "") == "GROK" else EXIT_MAX_HOLD_SECONDS)),
            )
            if pos.tp_price <= 0:
                pos.tp_price = sortie.tp_price(pos.entry_price, pos.tp_pct)
            if pos.sl_price <= 0:
                pos.sl_price = (
                    sortie.trailed_sl_price(pos.entry_price) if pos.sl_moved else sortie.sl_price(pos.entry_price, pos.sl_pct)
                )
            self.positions[symbol] = pos
            self.coins.restore(symbol, EN_POSITION)
            if row.get("id"):
                self.trade_ids[symbol] = int(row["id"])
        self.bot_cash = float(self.journal.get_kv("bot_cash", self.bot_cash))
        self._persist_positions()
        self._note("reprise", {"positions": list(self.positions), "mode": "PAPER"})

    def _next_paper_id(self) -> int:
        self._paper_order_seq += 1
        self.journal.set_kv("paper_order_seq", self._paper_order_seq)
        return self._paper_order_seq

    async def _on_market(self, data: dict[str, Any]) -> None:
        event = data.get("e")
        now = _now_ms()
        if event == "kline":
            symbol = data["s"]
            k = data["k"]
            candle = Candle(
                open_time=int(k["t"]),
                open=float(k["o"]),
                high=float(k["h"]),
                low=float(k["l"]),
                close=float(k["c"]),
                volume=float(k["v"]),
                close_time=int(k["T"]),
                quote_volume=float(k.get("q", 0.0)),
                closed=bool(k["x"]),
            )
            snap = self.markets.get(symbol)
            if snap is None:
                return
            interval = k["i"]
            series_map = {
                "1m": snap.candles_m1,
                "5m": snap.candles_m5,
                "15m": snap.candles_m15,
                "1h": snap.candles_h1,
            }
            series = series_map.get(interval)
            if series is None:
                return
            upsert_candle(series, candle)
            snap.last_price = candle.close
            snap.last_event_ms = now
            if symbol == BTC_CONTEXT_SYMBOL:
                return
            if interval == "1m" and candle.closed:
                seen = self._closed_m1.setdefault(symbol, set())
                if candle.open_time in seen:
                    return
                seen.add(candle.open_time)
                closed_m1 = closed_only(snap.candles_m1)
                if len(closed_m1) >= 16:
                    snap.price_15m_ago = closed_m1[-16].close
                asyncio.create_task(self._on_m1_close(symbol, candle))
        elif event == "bookTicker" or ("b" in data and "a" in data and "s" in data):
            symbol = data["s"]
            snap = self.markets.get(symbol)
            if snap is None:
                return
            snap.book = BookTop(
                bid=float(data["b"]),
                ask=float(data["a"]),
                bid_qty=float(data.get("B", 0)),
                ask_qty=float(data.get("A", 0)),
                ts_ms=now,
            )
            snap.last_event_ms = now
            if snap.book.mid:
                snap.last_price = snap.book.mid
            if self.paper and symbol in self.positions:
                tick = snap.book.bid if snap.book and snap.book.bid else snap.last_price
                asyncio.create_task(self._paper_tick_exit(symbol, tick))
            if symbol in self.pending_signals:
                asyncio.create_task(self._track_signal(symbol))
        elif event in ("trade", "aggTrade"):
            symbol = data.get("s")
            snap = self.markets.get(symbol)
            if snap is None:
                return
            price = float(data.get("p") or 0)
            if price <= 0:
                return
            snap.last_price = price
            snap.last_event_ms = now
            if self.paper and symbol in self.positions:
                asyncio.create_task(self._paper_tick_exit(symbol, price))
            if symbol in self.pending_signals:
                asyncio.create_task(self._track_signal(symbol))

    async def _paper_tick_exit(self, symbol: str, tick_price: float) -> None:
        if symbol in self._exit_busy:
            return
        self._exit_busy.add(symbol)
        try:
            await self._manage_exit(symbol, tick_price=tick_price)
        finally:
            self._exit_busy.discard(symbol)

    async def _on_user(self, data: dict[str, Any]) -> None:
        if data.get("e") == "executionReport":
            symbol = data.get("s")
            status = data.get("X")
            side = data.get("S")
            if symbol in self.positions and side == "SELL" and status in ("FILLED", "PARTIALLY_FILLED"):
                filled = float(data.get("z") or data.get("l") or 0)
                last_qty = float(data.get("l") or 0)
                last_price = float(data.get("L") or 0)
                pos = self.positions[symbol]
                if status == "PARTIALLY_FILLED":
                    pos.remaining_qty = max(0.0, pos.qty - filled)
                    self._note("partiel", {"symbol": symbol, "remaining": pos.remaining_qty})
                if status == "FILLED":
                    await self._finalize_exit(symbol, last_price or pos.entry_price, "exécution OCO/marché")

    def _log_refusal(self, symbol: str, verdict) -> None:
        self.journal.log_rejection(
            symbol,
            verdict.agent,
            verdict.reason,
            rule=getattr(verdict, "rule", "") or "",
            value=getattr(verdict, "value", "") or "",
            threshold=getattr(verdict, "threshold", "") or "",
        )

    def _sync_wait_state(self, symbol: str, fib) -> None:
        current = self.coins.get(symbol)
        if current == SIGNAL:
            self.coins.move(symbol, ATTENTE_H)
            current = ATTENTE_H
        if fib.confirmed and current == ATTENTE_H:
            self.coins.move(symbol, ATTENTE_REPLI)

    async def _on_m1_close(self, symbol: str, candle: Candle) -> None:
        t0 = time.perf_counter()
        self._pulse("scout", "scan", f"Scan {symbol}")
        snap = self.markets[symbol]
        verdict = scout(symbol, snap.candles_m1)
        ratio = volume_ratio(snap.candles_m1) or 0.0
        self._update_scan(symbol, verdict.yes, ratio, verdict.reason, snap)
        if self.strategy_mode == "GROK":
            for pos_symbol in list(self.positions):
                await self._manage_exit(pos_symbol)
            self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            self.last_decision_ms = _now_ms()
            return
        if verdict.yes and self.coins.get(symbol) not in ACTIVE:
            self.coins.move(symbol, SIGNAL)
            self.pending_signals[symbol] = Signal(
                symbol=symbol,
                candle=candle,
                volume_ratio=ratio,
                created_ms=_now_ms(),
            )
            self._note("signal", {"symbol": symbol, "ratio": ratio, "reason": verdict.reason, "etat": SIGNAL})
            self.coins.move(symbol, ATTENTE_H)

        # Le coin qui vient de clôturer est suivi tout de suite. Les autres coins
        # signalés restent suivis sur leurs propres ticks.
        current = self.pending_signals.get(symbol)
        if current is not None:
            await self._try_entry(current, t0, allow_entry=True)

        # Sorties
        for pos_symbol in list(self.positions):
            await self._manage_exit(pos_symbol)

        self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
        self.last_decision_ms = _now_ms()

    async def _try_entry(
        self,
        signal: Signal,
        t0: float,
        record_rejection: bool = True,
        allow_entry: bool = True,
    ) -> None:
        if self.strategy_mode == "GROK":
            return
        symbol = signal.symbol
        snap = self.markets[symbol]
        closed = closed_only(snap.candles_m1)
        after = 0
        for c in closed:
            if c.open_time > signal.candle.open_time:
                after += 1
        signal.candles_waited = after
        if after == 0:
            if self.coins.get(symbol) == SIGNAL:
                self.coins.move(symbol, ATTENTE_H)
            return
        fib = compute_fib(signal, snap.candles_m1, live_price=snap.last_price)
        self._sync_wait_state(symbol, fib)
        if tracking_done(signal, snap.candles_m1, live_price=snap.last_price):
            self.pending_signals.pop(symbol, None)
            if self.coins.get(symbol) in (SIGNAL, ATTENTE_H, ATTENTE_REPLI, ENTREE):
                self.coins.move(symbol, ANNULE)
            self.journal.log_rejection(
                symbol,
                "FIBONACCI",
                fib.reason or "repli annulé",
                rule=fib.rule,
                value=fib.value,
                threshold=fib.threshold,
            )
            return

        self._pulse("fibonacci", "travail", f"Fibonacci {symbol}")
        # ENTRÉE seulement sur bougie M1 clôturée. Les ticks servent à l'annulation sous 78,6 %.
        if not allow_entry:
            return
        v_fib = fibonacci(signal, snap.candles_m1, live_price=snap.last_price)
        if not v_fib.yes:
            if self.coins.get(symbol) == ENTREE:
                self.coins.move(symbol, ATTENTE_REPLI)
            return
        if fib.entry_close is not None:
            signal.entry_close = fib.entry_close
        elif closed:
            signal.entry_close = closed[-1].close
        if self.coins.get(symbol) == ATTENTE_REPLI:
            self.coins.move(symbol, ENTREE)
        elif self.coins.get(symbol) == ATTENTE_H:
            self.coins.move(symbol, ATTENTE_REPLI)
            self.coins.move(symbol, ENTREE)

        # Âge mesuré avant tout appel réseau : une donnée de plus de 3 s interdit l'achat.
        age = (_now_ms() - snap.last_event_ms) / 1000.0 if snap.last_event_ms else 999.0

        # Rafraîchir carnet / profondeur juste avant le filtre. Ce temps réseau
        # n'entre pas dans la latence de décision.
        try:
            fresh_depth = (_now_ms() - self._depth_ms.get(symbol, 0)) < 1000 and snap.asks
            if not fresh_depth:
                depth = await self.market.depth(symbol, 50)
                snap.asks = [(float(p), float(q)) for p, q in depth.get("asks", [])]
                t24 = await self.market.ticker_24h(symbol)
                snap.quote_volume_24h = float(t24.get("quoteVolume", snap.quote_volume_24h))
                self._depth_ms[symbol] = _now_ms()
        except Exception as exc:  # noqa: BLE001
            if record_rejection:
                self.journal.log_rejection(
                    symbol,
                    "FILTRE",
                    f"carnet indisponible: {exc}",
                    rule="carnet",
                    value=str(exc),
                    threshold="disponible",
                )
            return

        exchange_free = await self._exchange_usdt_free()
        t_decision = time.perf_counter()
        v_filtre = filtre(
            symbol,
            quote_volume_24h=snap.quote_volume_24h,
            book=snap.book,
            asks=snap.asks,
            last_price=snap.last_price,
            price_15m_ago=snap.price_15m_ago,
            status=snap.status,
        )
        self._pulse("filtre", "oui" if v_filtre.yes else "refus", v_filtre.reason)
        v_marche = marche(self._meme_changes_15m())
        self._pulse("marche", "oui" if v_marche.yes else "refus", v_marche.reason)
        v_tendance = tendance(symbol, snap.candles_m5, snap.candles_m15, snap.last_price)
        self._pulse("tendance", "oui" if v_tendance.yes else "refus", v_tendance.reason)
        self._pulse("fibonacci", "oui", v_fib.reason)

        risk_state = RiskState(
            open_symbols=list(self.positions),
            bot_cash_usdt=self.bot_cash,
            daily_pnl_net=self.daily_pnl,
            consecutive_losses=self.consecutive_losses,
            pause_until_ms=self.pause_until_ms,
            stopped_until_next_day=self.stopped_until_next_day,
            target_reached=self.target_reached,
            now_ms=_now_ms(),
        )
        v_risque = risque(symbol, risk_state)
        self._pulse("risque", "oui" if v_risque.yes else "refus", v_risque.reason)

        latency = (time.perf_counter() - t_decision) * 1000.0
        v_maitre = maitre(
            symbol,
            scout_yes=True,
            filtre=v_filtre,
            marche=v_marche,
            tendance=v_tendance,
            fibonacci=v_fib,
            risque=v_risque,
            bot_cash_usdt=self.bot_cash,
            exchange_usdt_free=exchange_free,
            already_in_position=symbol in self.positions,
            pending_buy=symbol in self.pending_buys,
            data_age_seconds=age,
            buys_halted=self.buys_halted,
            decision_latency_ms=latency,
            entry_close=signal.entry_close,
            last_price=snap.last_price,
        )
        self._pulse("maitre", "oui" if v_maitre.yes else "refus", v_maitre.reason)
        if not v_maitre.yes:
            if record_rejection:
                for v in (v_filtre, v_marche, v_tendance, v_fib, v_risque, v_maitre):
                    if not v.yes:
                        self._log_refusal(symbol, v)
            if v_maitre.rule == "prix > 0,3 % au-dessus de la clôture d'entrée":
                self.pending_signals.pop(symbol, None)
                if self.coins.get(symbol) in (SIGNAL, ATTENTE_H, ATTENTE_REPLI, ENTREE):
                    self.coins.move(symbol, ANNULE)
            return
        try:
            signal.setup = "FIB"
            signal.bought = True
            await self._buy(symbol, quote=POSITION_SIZE_USDT, proof=False, setup="FIB")
        except Exception as exc:  # noqa: BLE001
            signal.bought = False
            self.journal.log_rejection(
                symbol,
                "MAÎTRE",
                f"achat non exécuté: {exc}",
                rule="achat marché",
                value=str(exc),
                threshold="exécuté",
            )
            self.last_error = str(exc)
            return
        self.pending_signals.pop(symbol, None)
        if self.coins.get(symbol) == ENTREE:
            self.coins.move(symbol, EN_POSITION)

    async def _track_signal(self, symbol: str) -> None:
        """Suit le coin en temps réel : agents 2 à 4 à jour, achat dès que tout est OUI."""
        signal = self.pending_signals.get(symbol)
        if signal is None or signal.bought or symbol in self._track_busy:
            return
        now = _now_ms()
        last = getattr(signal, "_last_track_ms", 0)
        if now - last < 1000:
            return
        signal._last_track_ms = now
        self._track_busy.add(symbol)
        try:
            await self._try_entry(signal, time.perf_counter(), record_rejection=False, allow_entry=False)
        finally:
            self._track_busy.discard(symbol)

    async def _buy(
        self,
        symbol: str,
        quote: float,
        proof: bool,
        setup: str = "",
        tp_pct: float = 2.7,
        sl_pct: float = 1.5,
        max_hold_seconds: int = EXIT_MAX_HOLD_SECONDS,
    ) -> dict[str, Any]:
        async with self._lock:
            if symbol in self.positions or symbol in self.pending_buys:
                raise RuntimeError("doublon")
            self.pending_buys.add(symbol)
        try:
            if self.paper:
                return await self._paper_buy(
                    symbol,
                    quote,
                    proof,
                    setup=setup,
                    tp_pct=tp_pct,
                    sl_pct=sl_pct,
                    max_hold_seconds=max_hold_seconds,
                )
            client_id = f"sfk{uuid.uuid4().hex[:16]}"
            result = await self.ws_api.market_buy_quote(symbol, quote, client_id)
            fills = result.get("fills") or []
            executed_qty = float(result.get("executedQty") or 0)
            quote_spent = float(result.get("cummulativeQuoteQty") or 0)
            if executed_qty <= 0:
                raise RuntimeError(f"achat non exécuté: {result}")
            base_asset = self.filters.get(symbol, {}).get("base_asset") or symbol.replace("USDT", "")
            base_commission = 0.0
            for fill in fills:
                if fill.get("commissionAsset") == base_asset:
                    base_commission += float(fill.get("commission") or 0)
            # Exécution partielle ou frais prélevés sur la monnaie reçue.
            remaining_qty = max(0.0, executed_qty - base_commission)
            avg = quote_spent / executed_qty if executed_qty else 0.0
            fee = quote_spent * FEE_RATE
            # Si les fills donnent une commission, on l'utilise
            fee_from_fills = 0.0
            for fill in fills:
                commission = float(fill.get("commission", 0))
                asset = fill.get("commissionAsset")
                if asset == "USDT":
                    fee_from_fills += commission
                elif asset and asset != "USDT":
                    fee_from_fills += commission * avg
            if fee_from_fills > 0:
                fee = fee_from_fills
            if not proof:
                self.bot_cash -= quote_spent + (fee if fee_from_fills == 0 else 0)
                # capital bot : on retire le notionnel ; les frais sont dans le PnL
                self.bot_cash = max(0.0, self.bot_cash)
            pos = Position(
                symbol=symbol,
                qty=executed_qty,
                entry_price=avg,
                entry_quote=quote_spent,
                entry_fee=fee,
                opened_ms=_now_ms(),
                order_id=int(result.get("orderId") or 0),
                client_order_id=client_id,
                remaining_qty=remaining_qty,
                proof=proof,
                setup=setup,
            )
            self.positions[symbol] = pos
            trade_id = self.journal.open_trade(
                {
                    "symbol": symbol,
                    "qty": executed_qty,
                    "entry_price": avg,
                    "entry_quote": quote_spent,
                    "fees": fee,
                    "opened_ms": pos.opened_ms,
                    "proof": proof,
                    "buy_order_id": pos.order_id,
                    "setup": setup,
                }
            )
            self.trade_ids[symbol] = trade_id
            self._persist_positions()
            self._pulse("maitre", "achat", f"Achat {symbol}")
            label = "PREUVE " if proof else ""
            msg = (
                f"SONFACK SFK — {label}ACHAT {symbol} qty={executed_qty} "
                f"prix={avg:.8f} ordre={pos.order_id}"
            )
            self._note("achat", {"symbol": symbol, "order": result, "proof": proof})
            await self.telegram.send(msg)
            # Pose OCO immédiatement
            sl_ok = await self._place_oco(pos)
            if not sl_ok:
                await self._market_sell(symbol, "pose du SL échouée, vente immédiate")
            return {"buy": result, "position": symbol, "proof": proof}
        finally:
            self.pending_buys.discard(symbol)

    async def _paper_buy(
        self,
        symbol: str,
        quote: float,
        proof: bool,
        setup: str = "",
        tp_pct: float = 2.7,
        sl_pct: float = 1.5,
        max_hold_seconds: int = EXIT_MAX_HOLD_SECONDS,
    ) -> dict[str, Any]:
        filt = self.filters.get(symbol, {"step_size": 0.00000001, "min_qty": 0.0, "min_notional": 5.0})
        if setup == "GROK":
            book = await self.market.book_ticker(symbol)
            ask = float(book.get("askPrice") or 0)
            fill = simulate_grok_buy(
                ask,
                quote,
                step_size=float(filt.get("step_size", 0.00000001)),
                min_qty=float(filt.get("min_qty", 0.0)),
                min_notional=float(filt.get("min_notional", 5.0)),
            )
            snap = self.markets.get(symbol)
            if snap is not None:
                snap.book = BookTop(
                    bid=float(book.get("bidPrice") or 0),
                    ask=ask,
                    bid_qty=float(book.get("bidQty") or 0),
                    ask_qty=float(book.get("askQty") or 0),
                    ts_ms=_now_ms(),
                )
                snap.last_price = ask
                snap.last_event_ms = _now_ms()
        else:
            depth = await self.market.depth(symbol, 100)
            asks = depth.get("asks") or []
            if not asks:
                raise PaperFillError("carnet asks vide, aucun prix inventé")
            fill = simulate_market_buy(
                asks,
                quote,
                step_size=float(filt.get("step_size", 0.00000001)),
                min_qty=float(filt.get("min_qty", 0.0)),
                min_notional=float(filt.get("min_notional", 5.0)),
            )
        order_id = self._next_paper_id()
        if (not proof) or self.paper:
            self.bot_cash -= fill["quote"] + fill["fee"]
            self.bot_cash = max(0.0, self.bot_cash)
            self._persist_risk()
        pos = Position(
            symbol=symbol,
            qty=fill["qty"],
            entry_price=fill["price"],
            entry_quote=fill["quote"],
            entry_fee=fill["fee"],
            opened_ms=_now_ms(),
            order_id=order_id,
            client_order_id=f"paper{order_id}",
            remaining_qty=fill["qty"],
            proof=proof,
            setup=setup,
            tp_pct=tp_pct,
            sl_pct=sl_pct,
            max_hold_seconds=max_hold_seconds,
        )
        self.positions[symbol] = pos
        trade_id = self.journal.open_trade(
            {
                "symbol": symbol,
                "qty": fill["qty"],
                "entry_price": fill["price"],
                "entry_quote": fill["quote"],
                "fees": fill["fee"],
                "opened_ms": pos.opened_ms,
                "proof": proof,
                "buy_order_id": order_id,
                "setup": setup,
            }
        )
        self.trade_ids[symbol] = trade_id
        self._persist_positions()
        self._pulse("maitre", "achat", f"Achat virtuel {symbol}")
        self._note(
            "achat",
            {
                "symbol": symbol,
                "qty": fill["qty"],
                "price": fill["price"],
                "quote": fill["quote"],
                "fee": fill["fee"],
                "paper": True,
                "proof": proof,
            },
        )
        await self.telegram.send(
            f"SONFACK SFK — ACHAT VIRTUEL {symbol} qty={fill['qty']} prix={fill['price']:.8f}"
        )
        sl_ok = await self._place_oco(pos)
        if not sl_ok:
            await self._market_sell(symbol, "pose du SL échouée, vente immédiate")
        return {"buy": fill, "position": symbol, "proof": proof, "paper": True}

    async def _place_oco(self, pos: Position) -> bool:
        if self.paper:
            filt = self.filters.get(pos.symbol, {"tick_size": 0.00000001})
            pos.tp_price = round_tick(sortie.tp_price(pos.entry_price, pos.tp_pct), filt["tick_size"])
            pos.sl_price = round_tick(sortie.sl_price(pos.entry_price, pos.sl_pct), filt["tick_size"])
            pos.oco_list_id = self._next_paper_id()
            self._pulse("sortie", "oco", f"OCO virtuel {pos.symbol}")
            self._persist_positions()
            return pos.tp_price > 0 and pos.sl_price > 0
        plan = sortie.plan_exit(pos, pos.entry_price, _now_ms(), sl_ok=True)
        if plan.action != "PLACE_OCO":
            plan_tp = sortie.tp_price(pos.entry_price)
            plan_sl = sortie.sl_price(pos.entry_price)
        else:
            plan_tp = plan.tp_price or sortie.tp_price(pos.entry_price)
            plan_sl = plan.sl_price or sortie.sl_price(pos.entry_price)
        filt = self.filters.get(pos.symbol, {"tick_size": 0.00000001, "step_size": 0.00000001})
        qty = round_step(pos.remaining_qty, filt["step_size"])
        tp = round_tick(plan_tp, filt["tick_size"])
        sl = round_tick(plan_sl, filt["tick_size"])
        try:
            result = await self.ws_api.place_oco_sell(
                pos.symbol,
                self._fmt(qty, filt["step_size"]),
                self._fmt(tp, filt["tick_size"]),
                self._fmt(sl, filt["tick_size"]),
                f"oco{uuid.uuid4().hex[:14]}",
            )
            pos.oco_list_id = int(result.get("orderListId") or 0)
            pos.tp_price = tp
            pos.sl_price = sl
            self._pulse("sortie", "oco", f"OCO {pos.symbol}")
            self._persist_positions()
            return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"OCO {pos.symbol}: {exc}"
            await self.telegram.send(f"SONFACK SFK — pose SL/OCO échouée {pos.symbol}: {exc}")
            return False

    async def _manage_exit(self, symbol: str, tick_price: Optional[float] = None) -> None:
        pos = self.positions.get(symbol)
        if not pos:
            return
        if self.paper:
            await self._manage_paper_exit(symbol, tick_price)
            return
        snap = self.markets.get(symbol)
        last = snap.last_price if snap else pos.entry_price
        plan = sortie.plan_exit(pos, last, _now_ms(), sl_ok=True)
        self._pulse("sortie", plan.action.lower(), plan.reason)
        if plan.action == "HOLD":
            return
        if plan.action == "PLACE_OCO":
            ok = await self._place_oco(pos)
            if not ok:
                await self._market_sell(symbol, "pose du SL échouée, vente immédiate")
            return
        if plan.action == "MOVE_SL":
            try:
                if pos.oco_list_id:
                    await self.ws_api.cancel_order_list(symbol, pos.oco_list_id)
                pos.oco_list_id = None
                pos.sl_moved = True
                # Repose OCO avec SL à +0,3 %
                filt = self.filters.get(symbol, {"tick_size": 0.00000001, "step_size": 0.00000001})
                qty = round_step(pos.remaining_qty, filt["step_size"])
                tp = round_tick(sortie.tp_price(pos.entry_price), filt["tick_size"])
                sl = round_tick(sortie.trailed_sl_price(pos.entry_price), filt["tick_size"])
                result = await self.ws_api.place_oco_sell(
                    symbol,
                    self._fmt(qty, filt["step_size"]),
                    self._fmt(tp, filt["tick_size"]),
                    self._fmt(sl, filt["tick_size"]),
                    f"trl{uuid.uuid4().hex[:14]}",
                )
                pos.oco_list_id = int(result.get("orderListId") or 0)
                pos.tp_price = tp
                pos.sl_price = sl
                self._persist_positions()
                await self.telegram.send(f"SONFACK SFK — SL remonté à +0,3 % sur {symbol}")
            except Exception as exc:  # noqa: BLE001
                await self.telegram.send(f"SONFACK SFK — échec remontée SL {symbol}: {exc}")
                await self._market_sell(symbol, "pose du SL échouée, vente immédiate")
            return
        if plan.action in ("MARKET_SELL", "EMERGENCY_SELL"):
            await self._market_sell(symbol, plan.reason)

    async def _manage_paper_exit(self, symbol: str, tick_price: Optional[float]) -> None:
        pos = self.positions.get(symbol)
        if not pos:
            return
        snap = self.markets.get(symbol)
        last = tick_price if tick_price and tick_price > 0 else (snap.last_price if snap else pos.entry_price)
        bid = snap.book.bid if snap and snap.book and snap.book.bid else last
        if pos.oco_list_id is None or pos.tp_price <= 0 or pos.sl_price <= 0:
            ok = await self._place_oco(pos)
            if not ok:
                await self._market_sell(symbol, "pose du SL échouée, vente immédiate")
                return
        held_s = (_now_ms() - pos.opened_ms) / 1000.0
        max_hold = pos.max_hold_seconds or EXIT_MAX_HOLD_SECONDS
        if held_s >= max_hold:
            hold_reason = (
                f"{symbol}: 24 h écoulées, vente au marché"
                if max_hold >= GROK_MAX_HOLD_SECONDS
                else f"{symbol}: 15 min écoulées, vente au marché"
            )
            self._pulse("sortie", "market_sell", hold_reason)
            await self._market_sell(symbol, hold_reason)
            return
        trail = pos.entry_price * (1.0 + 1.5 / 100.0)
        if (not pos.sl_moved) and (last + 1e-12 >= trail or bid + 1e-12 >= trail):
            filt = self.filters.get(symbol, {"tick_size": 0.00000001})
            pos.sl_moved = True
            pos.sl_price = round_tick(sortie.trailed_sl_price(pos.entry_price), filt["tick_size"])
            self._persist_positions()
            self._pulse("sortie", "move_sl", f"{symbol}: SL remonté à +0,3 %")
            await self.telegram.send(f"SONFACK SFK — SL remonté à +0,3 % sur {symbol}")
        if last + 1e-12 >= pos.tp_price or bid + 1e-12 >= pos.tp_price:
            await self._market_sell(symbol, f"{symbol}: TP +{pos.tp_pct:g} % touché")
            return
        if last <= pos.sl_price + 1e-12 or bid <= pos.sl_price + 1e-12:
            reason = "SL suivi +0,3 %" if pos.sl_moved else f"SL -{pos.sl_pct:g} %"
            await self._market_sell(symbol, f"{symbol}: {reason}")

    async def _market_sell(self, symbol: str, reason: str) -> None:
        pos = self.positions.get(symbol)
        if not pos:
            return
        if self.paper:
            await self._paper_sell(symbol, reason)
            return
        try:
            if pos.oco_list_id:
                try:
                    await self.ws_api.cancel_order_list(symbol, pos.oco_list_id)
                except Exception:
                    try:
                        await self.ws_api.cancel_open_orders(symbol)
                    except Exception:
                        pass
            # Ne vendre que la quantité du bot, jamais le surplus du compte démo.
            qty = pos.remaining_qty
            try:
                account = await self.rest.account()
                base = self.filters.get(symbol, {}).get("base_asset") or symbol.replace("USDT", "")
                for bal in account.get("balances", []):
                    if bal["asset"] == base:
                        free = float(bal["free"])
                        qty = min(qty, free)
                        break
            except Exception:
                pass
            filt = self.filters.get(symbol, {"step_size": 0.00000001})
            qty = round_step(qty, filt["step_size"])
            if qty <= 0:
                await self._finalize_exit(symbol, pos.entry_price, reason)
                return
            result = await self.ws_api.market_sell_qty(
                symbol, self._fmt(qty, filt["step_size"]), f"sell{uuid.uuid4().hex[:14]}"
            )
            executed = float(result.get("executedQty") or 0)
            quote = float(result.get("cummulativeQuoteQty") or 0)
            price = quote / executed if executed else pos.entry_price
            if executed + 1e-12 < pos.remaining_qty:
                pos.remaining_qty -= executed
                self._note("partiel", {"symbol": symbol, "sold": executed, "remaining": pos.remaining_qty})
                if pos.remaining_qty > 0:
                    # Relance pour le reste
                    await self._market_sell(symbol, reason + " (reste partiel)")
                    return
            await self._finalize_exit(symbol, price, reason, sell_order_id=int(result.get("orderId") or 0), exit_quote=quote)
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"Vente {symbol}: {exc}"
            await self.telegram.send(f"SONFACK SFK — erreur vente {symbol}: {exc}")

    async def _paper_sell(self, symbol: str, reason: str) -> None:
        pos = self.positions.get(symbol)
        if not pos:
            return
        try:
            filt = self.filters.get(symbol, {"step_size": 0.00000001, "min_qty": 0.0, "min_notional": 5.0})
            if pos.setup == "GROK":
                book = await self.market.book_ticker(symbol)
                bid = float(book.get("bidPrice") or 0)
                fill = simulate_grok_sell(
                    bid,
                    pos.remaining_qty,
                    step_size=float(filt.get("step_size", 0.00000001)),
                    min_qty=float(filt.get("min_qty", 0.0)),
                )
            else:
                depth = await self.market.depth(symbol, 100)
                bids = depth.get("bids") or []
                if not bids:
                    raise PaperFillError("carnet bids vide, aucun prix inventé")
                fill = simulate_market_sell(
                    bids,
                    pos.remaining_qty,
                    step_size=float(filt.get("step_size", 0.00000001)),
                    min_qty=float(filt.get("min_qty", 0.0)),
                    min_notional=float(filt.get("min_notional", 5.0)),
                )
            sold_qty = float(getattr(pos, "_paper_sold_qty", 0.0)) + fill["qty"]
            sold_quote = float(getattr(pos, "_paper_sold_quote", 0.0)) + fill["quote"]
            pos._paper_sold_qty = sold_qty
            pos._paper_sold_quote = sold_quote
            if fill["partial"]:
                pos.remaining_qty = max(0.0, pos.remaining_qty - fill["qty"])
                self._note("partiel", {"symbol": symbol, "sold": fill["qty"], "remaining": pos.remaining_qty})
                self._persist_positions()
                if pos.remaining_qty > 0:
                    await self._paper_sell(symbol, reason + " (reste partiel)")
                    return
            exit_quote = sold_quote
            exit_price = exit_quote / sold_qty if sold_qty else fill["price"]
            await self._finalize_exit(
                symbol,
                exit_price,
                reason,
                sell_order_id=self._next_paper_id(),
                exit_quote=exit_quote,
            )
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"Vente virtuelle {symbol}: {exc}"
            await self.telegram.send(f"SONFACK SFK — erreur vente virtuelle {symbol}: {exc}")

    async def _finalize_exit(
        self,
        symbol: str,
        exit_price: float,
        reason: str,
        sell_order_id: Optional[int] = None,
        exit_quote: Optional[float] = None,
    ) -> None:
        pos = self.positions.pop(symbol, None)
        if not pos:
            return
        quote = exit_quote if exit_quote is not None else pos.qty * exit_price
        sell_fee = quote * FEE_RATE
        fees = pos.entry_fee + sell_fee
        pnl = quote - pos.entry_quote - fees
        if (not pos.proof) or self.paper:
            self.bot_cash += quote - sell_fee
        if not pos.proof:
            self.daily_pnl += pnl
            self.consecutive_losses, pause_until, stopped, alert = pause_after_close(
                pnl_net=pnl,
                daily_pnl_net=self.daily_pnl,
                consecutive_losses=self.consecutive_losses,
                now_ms=_now_ms(),
            )
            if pause_until:
                self.pause_until_ms = max(self.pause_until_ms, pause_until)
            if stopped:
                self.stopped_until_next_day = True
                self.buys_halted = True
            if self.daily_pnl >= DAILY_TARGET_USDT:
                self.target_reached = True
                self.buys_halted = True
                alert = (alert + " " if alert else "") + "Objectif du jour +30 USDT net atteint."
            if alert:
                await self.telegram.send(f"SONFACK SFK — {alert}")
        trade_id = self.trade_ids.pop(symbol, None)
        if trade_id:
            self.journal.close_trade(
                trade_id,
                {
                    "exit_price": exit_price,
                    "exit_quote": quote,
                    "fees": fees,
                    "pnl_net": pnl,
                    "closed_ms": _now_ms(),
                    "reason": reason,
                    "sell_order_id": sell_order_id,
                },
            )
        self._persist_positions()
        self._persist_risk()
        self._pulse("sortie", "vente", f"Vente {symbol} {pnl:.3f} USDT")
        label = "PREUVE " if pos.proof else ""
        await self.telegram.send(
            f"SONFACK SFK — {label}VENTE {symbol} prix={exit_price:.8f} PnL net={pnl:.4f} USDT ({reason})"
        )
        if self.coins.get(symbol) == EN_POSITION:
            self.coins.move(symbol, TERMINE)
        self._note("vente", {"symbol": symbol, "pnl": pnl, "reason": reason, "proof": pos.proof, "etat": TERMINE})

    async def _exchange_usdt_free(self) -> float:
        if self.paper:
            return self.bot_cash
        if not self.keys_present:
            return 0.0
        try:
            account = await self.rest.account()
            for bal in account.get("balances", []):
                if bal["asset"] == "USDT":
                    return float(bal["free"])
        except Exception:
            return 0.0
        return 0.0

    async def _preview_poll(self) -> None:
        """Rafraîchit l'affichage avec des données publiques réelles si la démo est injoignable."""
        while True:
            try:
                await self._bootstrap_history()
                t0 = time.perf_counter()
                for symbol in self.symbols:
                    snap = self.markets.get(symbol)
                    if not snap:
                        continue
                    verdict = scout(symbol, snap.candles_m1)
                    ratio = volume_ratio(snap.candles_m1) or 0.0
                    self._update_scan(symbol, verdict.yes, ratio, verdict.reason, snap)
                    self._pulse("scout", "scan", f"Scan {symbol}")
                self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
            except Exception as exc:  # noqa: BLE001
                log.warning("preview: %s", exc)
            await asyncio.sleep(5.0)

    async def _housekeeping(self) -> None:
        while True:
            try:
                self._reset_day_if_needed()
                # Vérifie l'âge des données et les sorties temporelles
                for symbol in list(self.positions):
                    await self._manage_exit(symbol)
                today = now_utc().strftime("%Y-%m-%d")
                data = load_meme_list()
                if needs_daily_check(data, today):
                    await self._refresh_universe()
                await self._heartbeat()
            except Exception as exc:  # noqa: BLE001
                log.warning("housekeeping: %s", exc)
            await asyncio.sleep(1.0)

    async def _heartbeat(self) -> None:
        url = __import__("os").environ.get("HEALTHCHECKS_URL", "").strip()
        if not url:
            return
        now = _now_ms()
        if now - self.last_heartbeat_ms < 60_000:
            return
        self.last_heartbeat_ms = now
        health = self.health()
        if not health["ok"]:
            return
        try:
            import aiohttp

            timeout = aiohttp.ClientTimeout(total=8)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url) as resp:
                    if resp.status >= 300:
                        log.warning("healthchecks HTTP %s", resp.status)
        except Exception as exc:  # noqa: BLE001
            log.warning("healthchecks indisponible: %s", exc)

    def _reset_day_if_needed(self) -> None:
        key = kuwait_day_key()
        if key != self.day_key:
            self.day_key = key
            self.daily_pnl = 0.0
            self.consecutive_losses = 0
            self.pause_until_ms = 0
            self.stopped_until_next_day = False
            self.target_reached = False
            if not self.journal.get_kv("manual_stop", False):
                self.buys_halted = False
            self._persist_risk()
            self._note("jour", {"msg": "Reset quotidien 00:00 heure du Koweït"})

    def _persist_risk(self) -> None:
        self.journal.set_kv("bot_cash", self.bot_cash)
        self.journal.set_kv("daily_pnl", self.daily_pnl)
        self.journal.set_kv("day_key", self.day_key)
        self.journal.set_kv("consecutive_losses", self.consecutive_losses)
        self.journal.set_kv("pause_until_ms", self.pause_until_ms)
        self.journal.set_kv("stopped_until_next_day", self.stopped_until_next_day)
        self.journal.set_kv("target_reached", self.target_reached)
        self.journal.set_kv("buys_halted", self.buys_halted)

    def _persist_positions(self) -> None:
        payload = {}
        for symbol, pos in self.positions.items():
            payload[symbol] = {
                "qty": pos.qty,
                "entry_price": pos.entry_price,
                "entry_quote": pos.entry_quote,
                "entry_fee": pos.entry_fee,
                "opened_ms": pos.opened_ms,
                "order_id": pos.order_id,
                "remaining_qty": pos.remaining_qty,
                "proof": pos.proof,
                "tp_price": pos.tp_price,
                "sl_price": pos.sl_price,
                "sl_moved": pos.sl_moved,
                "oco_list_id": pos.oco_list_id,
                "setup": pos.setup,
                "tp_pct": pos.tp_pct,
                "sl_pct": pos.sl_pct,
                "max_hold_seconds": pos.max_hold_seconds,
            }
        self.journal.set_kv("positions", payload)

    def _pulse(self, agent: str, state: str, detail: str) -> None:
        row = self.agent_status.get(agent)
        if not row:
            return
        row["state"] = state
        row["detail"] = detail
        row["pulse"] = _now_ms()

    def _meme_changes_15m(self) -> list[float | None]:
        changes: list[float | None] = []
        for symbol in self.symbols:
            snap = self.markets.get(symbol)
            if snap is None or snap.price_15m_ago is None or snap.price_15m_ago <= 0 or snap.last_price <= 0:
                changes.append(None)
                continue
            changes.append((snap.last_price / snap.price_15m_ago - 1.0) * 100.0)
        return changes

    def _focus_symbol(self) -> tuple[str, str]:
        """Marché affiché : position, puis ENTRÉE, repli, signal, sinon le scan en tête."""
        for symbol in self.positions:
            return symbol, EN_POSITION
        ranked = {ENTREE: 0, ATTENTE_REPLI: 1, ATTENTE_H: 2, SIGNAL: 3}
        best = ""
        best_rank = 9
        for row in self.coins.rows():
            rank = ranked.get(row["etat"], 9)
            if rank < best_rank:
                best = row["symbol"]
                best_rank = rank
        if best:
            return best, self.coins.get(best)
        if self.pending_signals:
            symbol = next(iter(self.pending_signals))
            return symbol, self.coins.get(symbol) or SIGNAL
        for row in self.scan_rows:
            if row.get("signal"):
                return row["symbol"], SIGNAL
        if self.scan_rows:
            return self.scan_rows[0]["symbol"], self.scan_rows[0].get("etat") or "veille"
        if self.symbols:
            return self.symbols[0], "veille"
        return "", ""

    def _focus_chart(self) -> dict[str, Any]:
        """Données d'affichage du graphique live. Aucune décision de trading."""
        symbol, etat = self._focus_symbol()
        snap = self.markets.get(symbol) if symbol else None
        candles = []
        if snap is not None:
            for candle in snap.candles_m1[-90:]:
                candles.append(
                    {
                        "t": candle.open_time,
                        "o": candle.open,
                        "h": candle.high,
                        "l": candle.low,
                        "c": candle.close,
                        "v": candle.volume,
                    }
                )
        signal = self.pending_signals.get(symbol) if symbol else None
        fib = None
        signal_time = None
        if signal is not None and snap is not None:
            fib = compute_fib(signal, snap.candles_m1, live_price=snap.last_price).as_dict()
            signal_time = signal.candle.open_time
        pos = self.positions.get(symbol) if symbol else None
        exit_mark = None
        if symbol and pos is None:
            for trade in self.journal.recent_trades(20):
                if trade.get("symbol") == symbol and trade.get("exit_price"):
                    exit_mark = {
                        "price": trade.get("exit_price"),
                        "time": trade.get("closed_ms"),
                        "reason": trade.get("reason") or trade.get("status") or "",
                        "entry": trade.get("entry_price"),
                    }
                    break
        book = snap.book if snap is not None else None
        return {
            "symbol": symbol,
            "etat": etat,
            "candles": candles,
            "fib": fib,
            "signal_time": signal_time,
            "entry": pos.entry_price if pos else (exit_mark or {}).get("entry"),
            "tp": pos.tp_price if pos else None,
            "sl": pos.sl_price if pos else None,
            "exit": exit_mark,
            "last": snap.last_price if snap is not None else None,
            "spread": book.spread_pct if book else None,
            "bid": book.bid if book else None,
            "ask": book.ask if book else None,
            "bid_qty": book.bid_qty if book else None,
            "ask_qty": book.ask_qty if book else None,
        }

    def _coin_rows(self) -> list[dict[str, str]]:
        rows = self.coins.rows()
        for row in rows:
            if row["symbol"] in self.positions and row["etat"] != EN_POSITION:
                row["etat"] = EN_POSITION
        return rows

    def _update_scan(self, symbol: str, signal: bool, ratio: float, reason: str, snap: MarketSnapshot) -> None:
        row = {
            "symbol": symbol,
            "price": snap.last_price,
            "ratio": round(ratio, 2),
            "signal": signal,
            "etat": self.coins.get(symbol) or "veille",
            "reason": reason,
            "volume_24h": snap.quote_volume_24h,
            "spread": snap.book.spread_pct if snap.book else None,
            "age_s": round((_now_ms() - snap.last_event_ms) / 1000.0, 2) if snap.last_event_ms else None,
        }
        self.scan_rows = [r for r in self.scan_rows if r["symbol"] != symbol]
        self.scan_rows.append(row)
        self.scan_rows.sort(key=lambda r: r["ratio"], reverse=True)

    def _note(self, kind: str, payload: dict[str, Any]) -> None:
        item = {"ts_ms": _now_ms(), "kind": kind, "payload": payload}
        self.events.appendleft(item)
        self.journal.log_event(kind, payload)

    @staticmethod
    def _fmt(value: float, step: float) -> str:
        text = f"{step:.16f}".rstrip("0")
        decimals = len(text.split(".")[-1]) if "." in text else 0
        return f"{value:.{decimals}f}"
