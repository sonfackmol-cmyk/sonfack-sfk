"""Moteur 24/7 : flux, 8 agents, reprise, latence. Aucune IA dans la décision."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Optional

from sonfack_sfk.agents import filtre, marche, maitre, risque, scout, sniper, sortie, tendance
from sonfack_sfk.agents.risque import RiskState, pause_after_close
from sonfack_sfk.agents.scout import rank_signals, volume_ratio
from sonfack_sfk.agents.sniper import breakout_level
from sonfack_sfk.binance.rest import DemoRest, parse_filters, round_step, round_tick
from sonfack_sfk.binance.streams import DemoStreams
from sonfack_sfk.binance.userstream import DemoUserStream
from sonfack_sfk.binance.ws_api import DemoWsApi
from sonfack_sfk.clock import kuwait_day_key, now_utc
from sonfack_sfk.config import (
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    DATA_MAX_AGE_SECONDS,
    FEE_RATE,
    POSITION_SIZE_USDT,
    PROOF_TRADE_QUOTE_USDT,
    assert_demo_only,
    binance_credentials,
)
from sonfack_sfk.journal import Journal
from sonfack_sfk.models import BookTop, Candle, MarketSnapshot, Position, Signal
from sonfack_sfk.pairs import load_meme_list, needs_daily_check, verify_against_exchange
from sonfack_sfk.push import broadcast
from sonfack_sfk.telegram import TelegramAlerter

log = logging.getLogger("sonfack.engine")

AGENT_LABELS = {
    "scout": "Scout",
    "filtre": "Filtre",
    "marche": "Marché",
    "tendance": "Tendance",
    "sniper": "Sniper",
    "risque": "Risque",
    "sortie": "Sortie",
    "maitre": "Maître",
}


def _now_ms() -> int:
    return int(time.time() * 1000)


class Engine:
    def __init__(self) -> None:
        assert_demo_only()
        self.rest = DemoRest()
        self.ws_api = DemoWsApi()
        self.journal = Journal()
        self.telegram = TelegramAlerter()
        self.telegram.on_alert = self._push_alert
        self.last_heartbeat_ms = 0
        self.streams = DemoStreams(self._on_market)
        self.userstream = DemoUserStream(self.rest, self._on_user)
        self.symbols: list[str] = []
        self.exchange_symbols: dict[str, dict[str, Any]] = {}
        self.filters: dict[str, dict[str, float]] = {}
        self.markets: dict[str, MarketSnapshot] = {}
        self.btc = MarketSnapshot(symbol="BTCUSDT", last_price=0.0, last_event_ms=0)
        self.pending_signals: dict[str, Signal] = {}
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
        self.last_error = ""
        self.keys_present = all(binance_credentials())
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
                }
            )
        charts = {}
        for symbol, snap in list(self.markets.items())[:8]:
            charts[symbol] = [c.close for c in snap.candles_m1[-60:]]
        if self.btc.candles_m1:
            charts["BTCUSDT"] = [c.close for c in self.btc.candles_m1[-60:]]
        return {
            "name": "SONFACK SFK",
            "mode": "DEMO",
            "live_locked": True,
            "bot_cash": round(self.bot_cash, 4),
            "bot_equity": round(equity, 4),
            "capital": BOT_CAPITAL_USDT,
            "daily_pnl": round(self.daily_pnl, 4),
            "daily_target": DAILY_TARGET_USDT,
            "positions": positions,
            "trades": self.journal.recent_trades(40),
            "rejections": self.journal.recent_rejections(60),
            "agents": self.agent_status,
            "scan": self.scan_rows,
            "charts": charts,
            "latency_ms": round(self.last_latency_ms, 2),
            "buys_halted": self.buys_halted,
            "pause_until_ms": self.pause_until_ms,
            "stopped_until_next_day": self.stopped_until_next_day,
            "target_reached": self.target_reached,
            "streams_connected": self.streams.connected or (not self.demo_ok and bool(self.scan_rows)),
            "demo_ok": self.demo_ok,
            "keys_present": self.keys_present,
            "last_error": self.last_error,
            "day_key": self.day_key,
            "events": list(self.events)[:40],
            "symbols": self.symbols,
            "started": self.started,
        }

    def health(self) -> dict[str, Any]:
        now = _now_ms()
        newest = self.btc.last_event_ms
        for snap in self.markets.values():
            if snap.last_event_ms > newest:
                newest = snap.last_event_ms
        age_s = (now - newest) / 1000.0 if newest else None
        streams_ok = self.streams.connected or (not self.demo_ok and bool(self.scan_rows))
        fresh = age_s is not None and age_s <= 30
        ok = bool(self.started and streams_ok and fresh)
        return {
            "ok": ok,
            "mode": "DEMO",
            "name": "SONFACK SFK",
            "started": self.started,
            "demo_ok": self.demo_ok,
            "streams_connected": streams_ok,
            "data_age_s": None if age_s is None else round(age_s, 2),
            "keys_present": self.keys_present,
        }

    def _push_alert(self, text: str) -> None:
        broadcast(self.journal, "SONFACK SFK", text)

    async def start(self) -> None:
        if self.started:
            return
        self.started = True
        self._reset_day_if_needed()
        try:
            await self.rest.ping()
            self.demo_ok = True
        except Exception as exc:  # noqa: BLE001
            self.demo_ok = False
            self.last_error = f"API démo injoignable: {exc}"
            log.error(self.last_error)
            await self.telegram.send(f"SONFACK SFK — erreur: {self.last_error}")
        await self._refresh_universe()
        await self._bootstrap_history()
        await self._recover_positions()
        if self.demo_ok:
            streams = []
            for symbol in ["BTCUSDT", *self.symbols]:
                low = symbol.lower()
                streams.extend(
                    [
                        f"{low}@kline_1m",
                        f"{low}@kline_5m",
                        f"{low}@kline_15m",
                        f"{low}@bookTicker",
                    ]
                )
            self.streams.set_streams(streams)
            await self.streams.start()
        else:
            # Hôte géo-restreint : affichage seulement, jamais d'ordre hors démo.
            self._bg.append(asyncio.create_task(self._preview_poll()))
        if self.keys_present:
            try:
                await self.ws_api.connect()
                await self.userstream.start()
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"Connexion ordres démo: {exc}"
                log.error(self.last_error)
        self._bg.append(asyncio.create_task(self._housekeeping()))
        self._note("moteur", {"msg": "SONFACK SFK démarré en mode DEMO"})
        await self.telegram.send("SONFACK SFK démarré — Binance Spot DEMO, capital bot 100 USDT.")

    async def stop_engine(self) -> None:
        await self.streams.stop()
        await self.userstream.stop()
        await self.ws_api.close()
        await self.rest.close()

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
        """Trade de preuve unique, hors stats stratégie, même chemin d'ordre/sortie."""
        if not self.keys_present:
            raise RuntimeError("Clés API démo manquantes")
        if symbol in self.positions:
            raise RuntimeError("Position déjà ouverte")
        result = await self._buy(symbol, quote=PROOF_TRADE_QUOTE_USDT, proof=True)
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
            info = await self.rest.exchange_info() if self.demo_ok else await self._public_get("/v3/exchangeInfo")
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
        for symbol in self.symbols:
            self.filters[symbol] = parse_filters(mapping[symbol])
            status = mapping[symbol].get("status", "TRADING")
            self.markets.setdefault(
                symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0, status=status)
            )
            self.markets[symbol].status = status

    async def _bootstrap_history(self) -> None:
        symbols = ["BTCUSDT", *self.symbols]
        sem = asyncio.Semaphore(8)

        async def load(symbol: str) -> None:
            async with sem:
                try:
                    if self.demo_ok:
                        m1 = await self.rest.klines(symbol, "1m", 200)
                        m5 = await self.rest.klines(symbol, "5m", 120)
                        m15 = await self.rest.klines(symbol, "15m", 120)
                        t24 = await self.rest.ticker_24h(symbol)
                        depth = await self.rest.depth(symbol, 50)
                        book = await self.rest.book_ticker(symbol)
                    else:
                        from sonfack_sfk.binance.rest import _parse_kline

                        raw_m1 = await self._public_get("/v3/klines", {"symbol": symbol, "interval": "1m", "limit": 200})
                        raw_m5 = await self._public_get("/v3/klines", {"symbol": symbol, "interval": "5m", "limit": 120})
                        raw_m15 = await self._public_get("/v3/klines", {"symbol": symbol, "interval": "15m", "limit": 120})
                        m1 = [_parse_kline(r) for r in raw_m1]
                        m5 = [_parse_kline(r) for r in raw_m5]
                        m15 = [_parse_kline(r) for r in raw_m15]
                        t24 = await self._public_get("/v3/ticker/24hr", {"symbol": symbol})
                        depth = await self._public_get("/v3/depth", {"symbol": symbol, "limit": 50})
                        book = await self._public_get("/v3/ticker/bookTicker", {"symbol": symbol})
                except Exception as exc:  # noqa: BLE001
                    log.warning("Historique %s: %s", symbol, exc)
                    return
                snap = self.btc if symbol == "BTCUSDT" else self.markets.setdefault(
                    symbol, MarketSnapshot(symbol=symbol, last_price=0.0, last_event_ms=0)
                )
                snap.candles_m1 = m1
                snap.candles_m5 = m5
                snap.candles_m15 = m15
                snap.last_price = m1[-1].close if m1 else 0.0
                snap.last_event_ms = _now_ms()
                snap.quote_volume_24h = float(t24.get("quoteVolume", 0.0))
                snap.price_15m_ago = m1[-16].close if len(m1) >= 16 else None
                snap.asks = [(float(p), float(q)) for p, q in depth.get("asks", [])]
                snap.book = BookTop(
                    bid=float(book["bidPrice"]),
                    ask=float(book["askPrice"]),
                    bid_qty=float(book.get("bidQty", 0)),
                    ask_qty=float(book.get("askQty", 0)),
                    ts_ms=_now_ms(),
                )

        await asyncio.gather(*(load(s) for s in symbols))

    async def _recover_positions(self) -> None:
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
            )
            self.positions[symbol] = pos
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
            snap = self.btc if symbol == "BTCUSDT" else self.markets.get(symbol)
            if snap is None:
                return
            interval = k["i"]
            series = {"1m": snap.candles_m1, "5m": snap.candles_m5, "15m": snap.candles_m15}[interval]
            if series and series[-1].open_time == candle.open_time:
                series[-1] = candle
            else:
                series.append(candle)
                if len(series) > 300:
                    del series[:-300]
            snap.last_price = candle.close
            snap.last_event_ms = now
            if interval == "1m" and candle.closed:
                if len(snap.candles_m1) >= 16:
                    snap.price_15m_ago = snap.candles_m1[-16].close
                if symbol != "BTCUSDT":
                    asyncio.create_task(self._on_m1_close(symbol, candle))
        elif event == "bookTicker" or ("b" in data and "a" in data and "s" in data):
            symbol = data["s"]
            snap = self.btc if symbol == "BTCUSDT" else self.markets.get(symbol)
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

    async def _on_m1_close(self, symbol: str, candle: Candle) -> None:
        t0 = time.perf_counter()
        self._pulse("scout", "scan", f"Scan {symbol}")
        snap = self.markets[symbol]
        verdict = scout(symbol, snap.candles_m1)
        ratio = volume_ratio(snap.candles_m1) or 0.0
        self._update_scan(symbol, verdict.yes, ratio, verdict.reason, snap)
        if verdict.yes:
            n_level = breakout_level(snap.candles_m1, len([c for c in snap.candles_m1 if c.closed]) - 1)
            self.pending_signals[symbol] = Signal(
                symbol=symbol,
                candle=candle,
                volume_ratio=ratio,
                created_ms=_now_ms(),
                breakout_level=n_level,
            )
            self._note("signal", {"symbol": symbol, "ratio": ratio, "reason": verdict.reason})

        # Sniper + pipeline d'entrée pour les signaux en cours, priorité au plus fort ratio
        ranked = sorted(self.pending_signals.values(), key=lambda s: s.volume_ratio, reverse=True)
        for signal in ranked:
            await self._try_entry(signal, t0)

        # Sorties
        for pos_symbol in list(self.positions):
            await self._manage_exit(pos_symbol)

        self.last_latency_ms = (time.perf_counter() - t0) * 1000.0
        self.last_decision_ms = _now_ms()

    async def _try_entry(self, signal: Signal, t0: float) -> None:
        symbol = signal.symbol
        snap = self.markets[symbol]
        closed = [c for c in snap.candles_m1 if c.closed]
        # expire après 10 bougies
        after = 0
        for c in closed:
            if c.open_time > signal.candle.open_time:
                after += 1
        signal.candles_waited = after
        if after > 10:
            self.pending_signals.pop(symbol, None)
            self.journal.log_rejection(symbol, "SNIPER", "fenêtre de 10 bougies M1 dépassée")
            return
        if after == 0:
            return

        self._pulse("sniper", "travail", f"Sniper {symbol}")
        v_sniper = sniper(signal, snap.candles_m1)
        if not v_sniper.yes:
            return

        # Âge mesuré avant tout appel réseau : une donnée de plus de 3 s interdit l'achat.
        age = (_now_ms() - snap.last_event_ms) / 1000.0 if snap.last_event_ms else 999.0

        # Rafraîchir carnet / profondeur juste avant le filtre. Ce temps réseau
        # n'entre pas dans la latence de décision.
        try:
            depth = await self.rest.depth(symbol, 50)
            snap.asks = [(float(p), float(q)) for p, q in depth.get("asks", [])]
            t24 = await self.rest.ticker_24h(symbol)
            snap.quote_volume_24h = float(t24.get("quoteVolume", snap.quote_volume_24h))
        except Exception as exc:  # noqa: BLE001
            self.journal.log_rejection(symbol, "FILTRE", f"carnet indisponible: {exc}")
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
        v_marche = marche(
            btc_price=self.btc.last_price,
            btc_price_15m_ago=self.btc.price_15m_ago,
            btc_m15=self.btc.candles_m15,
        )
        self._pulse("marche", "oui" if v_marche.yes else "refus", v_marche.reason)
        v_tendance = tendance(symbol, snap.candles_m5, snap.candles_m15, snap.last_price)
        self._pulse("tendance", "oui" if v_tendance.yes else "refus", v_tendance.reason)
        self._pulse("sniper", "oui", v_sniper.reason)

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
            sniper=v_sniper,
            risque=v_risque,
            bot_cash_usdt=self.bot_cash,
            exchange_usdt_free=exchange_free,
            already_in_position=symbol in self.positions,
            pending_buy=symbol in self.pending_buys,
            data_age_seconds=age,
            buys_halted=self.buys_halted,
            decision_latency_ms=latency,
        )
        self._pulse("maitre", "oui" if v_maitre.yes else "refus", v_maitre.reason)
        if not v_maitre.yes:
            for v in (v_filtre, v_marche, v_tendance, v_sniper, v_risque, v_maitre):
                if not v.yes:
                    self.journal.log_rejection(symbol, v.agent, v.reason)
            return
        await self._buy(symbol, quote=POSITION_SIZE_USDT, proof=False)
        self.pending_signals.pop(symbol, None)

    async def _buy(self, symbol: str, quote: float, proof: bool) -> dict[str, Any]:
        async with self._lock:
            if symbol in self.positions or symbol in self.pending_buys:
                raise RuntimeError("doublon")
            self.pending_buys.add(symbol)
        try:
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

    async def _place_oco(self, pos: Position) -> bool:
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

    async def _manage_exit(self, symbol: str) -> None:
        pos = self.positions.get(symbol)
        if not pos:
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

    async def _market_sell(self, symbol: str, reason: str) -> None:
        pos = self.positions.get(symbol)
        if not pos:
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
        if not pos.proof:
            self.bot_cash += quote - sell_fee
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
        self._note("vente", {"symbol": symbol, "pnl": pnl, "reason": reason, "proof": pos.proof})

    async def _exchange_usdt_free(self) -> float:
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
            }
        self.journal.set_kv("positions", payload)

    def _pulse(self, agent: str, state: str, detail: str) -> None:
        row = self.agent_status.get(agent)
        if not row:
            return
        row["state"] = state
        row["detail"] = detail
        row["pulse"] = _now_ms()

    def _update_scan(self, symbol: str, signal: bool, ratio: float, reason: str, snap: MarketSnapshot) -> None:
        row = {
            "symbol": symbol,
            "price": snap.last_price,
            "ratio": round(ratio, 2),
            "signal": signal,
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
