"""Backtest de recherche. N'altère pas la stratégie live.

Les paramètres par défaut reproduisent le cahier des charges. Un jeu de
recherche peut les surcharger uniquement pendant l'appel, puis les valeurs
d'origine sont restaurées. Le moteur live n'importe pas ce module.
"""

from __future__ import annotations

import json
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional
from zoneinfo import ZoneInfo

import importlib

scout_mod = importlib.import_module("sonfack_sfk.agents.scout")
sortie_mod = importlib.import_module("sonfack_sfk.agents.sortie")
filtre_mod = importlib.import_module("sonfack_sfk.agents.filtre")
from sonfack_sfk.agents.filtre import evaluate as filtre_eval
from sonfack_sfk.agents.marche import evaluate as marche_eval
from sonfack_sfk.agents.maitre import evaluate as maitre_eval
from sonfack_sfk.agents.risque import RiskState, evaluate as risque_eval, pause_after_close
from sonfack_sfk.agents.scout import evaluate as scout_eval, volume_ratio
from sonfack_sfk.agents.fibonacci import evaluate as fib_eval, tracking_done
from sonfack_sfk.agents.sortie import sl_price, tp_price, trailed_sl_price
from sonfack_sfk.agents.tendance import evaluate as tendance_eval
from sonfack_sfk.backtest import KLINE_DIR, ROOT, kuwait_day, load_csv, resample
from sonfack_sfk.config import (
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    FEE_RATE,
    FILTER_MIN_ASK_USDT,
    KUWAIT_TZ,
    POSITION_SIZE_USDT,
)
from sonfack_sfk.models import BookTop, Signal

KUWAIT = ZoneInfo(KUWAIT_TZ)


@dataclass(frozen=True)
class ResearchParams:
    name: str = "original"
    scout_volume_mult: float = 3.0
    exit_tp_pct: float = 2.7
    exit_sl_pct: float = 1.5
    exit_trail_trigger_pct: float = 1.5
    exit_trail_sl_pct: float = 0.3
    exit_max_hold_min: int = 15
    trail_enabled: bool = True
    exit_style: str = "percent"  # percent | fib_h | fib_1272 | fib_1618
    allow_breakout: bool = False
    allow_pullback: bool = False
    allowed_hours_kuwait: Optional[tuple[int, ...]] = None
    allowed_symbols: Optional[tuple[str, ...]] = None
    min_quote_volume_24h: float = 5_000_000.0


@dataclass
class Trade:
    symbol: str
    entry_type: str
    entry_ms: int
    exit_ms: int
    pnl: float
    reason: str
    hour_kuwait: int


_PATCH_TARGETS = (
    (scout_mod, "SCOUT_VOLUME_MULT"),
    (sortie_mod, "EXIT_TP_PCT"),
    (sortie_mod, "EXIT_SL_PCT"),
    (sortie_mod, "EXIT_TRAIL_TRIGGER_PCT"),
    (sortie_mod, "EXIT_TRAIL_SL_PCT"),
    (filtre_mod, "FILTER_MIN_QUOTE_VOLUME_24H"),
)


@contextmanager
def applied(params: ResearchParams) -> Iterator[None]:
    saved = [(mod, attr, getattr(mod, attr)) for mod, attr in _PATCH_TARGETS]
    scout_mod.SCOUT_VOLUME_MULT = params.scout_volume_mult
    sortie_mod.EXIT_TP_PCT = params.exit_tp_pct
    sortie_mod.EXIT_SL_PCT = params.exit_sl_pct
    sortie_mod.EXIT_TRAIL_TRIGGER_PCT = params.exit_trail_trigger_pct
    sortie_mod.EXIT_TRAIL_SL_PCT = params.exit_trail_sl_pct
    filtre_mod.FILTER_MIN_QUOTE_VOLUME_24H = params.min_quote_volume_24h
    try:
        yield
    finally:
        for mod, attr, value in saved:
            setattr(mod, attr, value)


@dataclass
class MarketData:
    symbols: list[str]
    series_m1: dict
    series_m5: dict
    series_m15: dict
    btc_m1: list
    btc_m15: list
    idx_m1: dict
    btc_idx: dict
    times: list[int]


def load_market() -> MarketData:
    meme = json.loads((ROOT / "data" / "meme_coins.json").read_text())["symbols"]
    series_m1 = {s: load_csv(KLINE_DIR / f"{s}-1m.csv") for s in meme}
    symbols = [s for s in meme if len(series_m1[s]) > 100]
    btc_m1 = load_csv(KLINE_DIR / "BTCUSDT-1m.csv")
    if not symbols or not btc_m1:
        raise RuntimeError("Klines manquantes")
    return MarketData(
        symbols=symbols,
        series_m1=series_m1,
        series_m5={s: resample(series_m1[s], 5) for s in symbols},
        series_m15={s: resample(series_m1[s], 15) for s in symbols},
        btc_m1=btc_m1,
        btc_m15=resample(btc_m1, 15),
        idx_m1={s: {c.open_time: i for i, c in enumerate(series_m1[s])} for s in symbols},
        btc_idx={c.open_time: i for i, c in enumerate(btc_m1)},
        times=[c.open_time for c in btc_m1],
    )


def _entry_type(reason: str, setup: str = "") -> str:
    if setup in ("A", "B", "C"):
        return setup
    if "Fibonacci C" in reason or "setup C" in reason:
        return "C"
    if "cassure-retest" in reason:
        return "A"
    if "repli" in reason:
        return "B"
    return "?"


def run_research(
    data: MarketData,
    params: ResearchParams,
    start_ms: int,
    end_ms: int,
) -> dict:
    symbols = list(data.symbols)
    if params.allowed_symbols:
        allowed = set(params.allowed_symbols)
        symbols = [s for s in symbols if s in allowed]
    hold_ms = params.exit_max_hold_min * 60 * 1000

    with applied(params):
        cash = BOT_CAPITAL_USDT
        positions: dict[str, dict] = {}
        pending: dict[str, Signal] = {}
        trades: list[Trade] = []
        daily_pnl = 0.0
        consecutive = 0
        pause_until = 0
        stopped = False
        target = False
        peak = cash
        max_dd = 0.0
        day = None
        m5_ptr = {s: 0 for s in symbols}
        m15_ptr = {s: 0 for s in symbols}
        btc15_ptr = 0

        def closed_until(series, ptr, t):
            while ptr + 1 < len(series) and series[ptr + 1].close_time <= t:
                ptr += 1
            return ptr

        times = [t for t in data.times if start_ms <= t < end_ms]
        # Les indicateurs ont besoin de l'historique antérieur : les séries restent complètes.
        for t in times:
            dkey = kuwait_day(t)
            if day is None:
                day = dkey
            elif dkey != day:
                day = dkey
                daily_pnl = 0.0
                consecutive = 0
                pause_until = 0
                stopped = False
                target = False

            for symbol in list(positions):
                i = data.idx_m1[symbol].get(t)
                if i is None:
                    continue
                candle = data.series_m1[symbol][i]
                pos = positions[symbol]
                exit_px = None
                reason = ""
                if candle.low <= pos["sl"]:
                    exit_px = pos["sl"]
                    reason = "SL_SUIVI" if pos["sl_moved"] else "SL"
                elif candle.high >= pos["tp"]:
                    exit_px = pos["tp"]
                    reason = "TP"
                elif params.exit_max_hold_min > 0 and t - pos["opened_ms"] >= hold_ms:
                    exit_px = candle.close
                    reason = "TIMEOUT_15M" if params.exit_max_hold_min == 15 else f"TIMEOUT_{params.exit_max_hold_min}M"
                else:
                    gain = (candle.high / pos["entry"] - 1.0) * 100.0
                    if params.trail_enabled and (not pos["sl_moved"]) and gain >= params.exit_trail_trigger_pct:
                        pos["sl"] = trailed_sl_price(pos["entry"])
                        pos["sl_moved"] = True
                if exit_px is not None:
                    proceeds = pos["qty"] * exit_px
                    fee_out = proceeds * FEE_RATE
                    pnl = proceeds - pos["quote"] - fee_out
                    cash += proceeds - fee_out
                    daily_pnl += pnl
                    trades.append(
                        Trade(
                            symbol=symbol,
                            entry_type=pos["entry_type"],
                            entry_ms=pos["opened_ms"],
                            exit_ms=t,
                            pnl=pnl,
                            reason=reason,
                            hour_kuwait=datetime.fromtimestamp(pos["opened_ms"] / 1000.0, tz=KUWAIT).hour,
                        )
                    )
                    consecutive, pause_until, stopped_now, _ = pause_after_close(
                        pnl_net=pnl,
                        daily_pnl_net=daily_pnl,
                        consecutive_losses=consecutive,
                        now_ms=t,
                    )
                    if stopped_now:
                        stopped = True
                    if daily_pnl >= DAILY_TARGET_USDT:
                        target = True
                    del positions[symbol]

            scored = []
            for symbol in symbols:
                i = data.idx_m1[symbol].get(t)
                if i is None or i < 21:
                    continue
                window = data.series_m1[symbol][max(0, i - 40) : i + 1]
                verdict = scout_eval(symbol, window)
                if verdict.yes:
                    scored.append((volume_ratio(window) or 0.0, symbol, i, window))
            scored.sort(reverse=True)
            for ratio, symbol, i, window in scored:
                pending[symbol] = Signal(
                    symbol=symbol,
                    candle=window[-1],
                    volume_ratio=ratio,
                    created_ms=t,
                )

            hour = datetime.fromtimestamp(t / 1000.0, tz=KUWAIT).hour
            hour_ok = params.allowed_hours_kuwait is None or hour in params.allowed_hours_kuwait

            for symbol, signal in list(pending.items()):
                i = data.idx_m1[symbol].get(t)
                if i is None:
                    continue
                window = data.series_m1[symbol][max(0, i - 120) : i + 1]
                after = sum(1 for c in window if c.open_time > signal.candle.open_time)
                if after == 0:
                    continue
                if tracking_done(signal, window):
                    del pending[symbol]
                    continue
                v_fib = fib_eval(signal, window)
                if not v_fib.yes:
                    continue
                if not hour_ok:
                    continue

                candle = data.series_m1[symbol][i]
                start = max(0, i - 1439)
                qv = sum(c.quote_volume or c.volume * c.close for c in data.series_m1[symbol][start : i + 1])
                price_15 = data.series_m1[symbol][i - 15].close if i >= 15 else None
                book = BookTop(bid=candle.close * 0.9999, ask=candle.close * 1.0001, ts_ms=t)
                asks = [(candle.close * 1.0001, (FILTER_MIN_ASK_USDT * 2) / (candle.close * 1.0001))]
                v_filtre = filtre_eval(
                    symbol,
                    quote_volume_24h=qv,
                    book=book,
                    asks=asks,
                    last_price=candle.close,
                    price_15m_ago=price_15,
                    status="TRADING",
                )
                btc_i = data.btc_idx.get(t)
                if btc_i is None:
                    continue
                btc_price = data.btc_m1[btc_i].close
                btc_ago = data.btc_m1[btc_i - 15].close if btc_i >= 15 else None
                btc15_ptr = closed_until(data.btc_m15, btc15_ptr, t + 60_000)
                v_marche = marche_eval(
                    btc_price=btc_price,
                    btc_price_15m_ago=btc_ago,
                    btc_m15=data.btc_m15[max(0, btc15_ptr - 80) : btc15_ptr + 1],
                )
                m5_ptr[symbol] = closed_until(data.series_m5[symbol], m5_ptr[symbol], t + 60_000)
                m15_ptr[symbol] = closed_until(data.series_m15[symbol], m15_ptr[symbol], t + 60_000)
                v_tendance = tendance_eval(
                    symbol,
                    data.series_m5[symbol][max(0, m5_ptr[symbol] - 80) : m5_ptr[symbol] + 1],
                    data.series_m15[symbol][max(0, m15_ptr[symbol] - 80) : m15_ptr[symbol] + 1],
                    candle.close,
                )
                v_risque = risque_eval(
                    symbol,
                    RiskState(
                        open_symbols=list(positions),
                        bot_cash_usdt=cash,
                        daily_pnl_net=daily_pnl,
                        consecutive_losses=consecutive,
                        pause_until_ms=pause_until,
                        stopped_until_next_day=stopped,
                        target_reached=target,
                        now_ms=t,
                    ),
                )
                v_maitre = maitre_eval(
                    symbol,
                    scout_yes=True,
                    filtre=v_filtre,
                    marche=v_marche,
                    tendance=v_tendance,
                    fibonacci=v_fib,
                    risque=v_risque,
                    bot_cash_usdt=cash,
                    exchange_usdt_free=cash,
                    already_in_position=symbol in positions,
                    pending_buy=False,
                    data_age_seconds=0.0,
                    buys_halted=stopped or target,
                    decision_latency_ms=0.0,
                )
                if not v_maitre.yes:
                    continue
                entry = candle.close
                fee_in = POSITION_SIZE_USDT * FEE_RATE
                qty = (POSITION_SIZE_USDT - fee_in) / entry
                cash -= POSITION_SIZE_USDT
                tp = tp_price(entry)
                sl = sl_price(entry)
                if params.exit_style != "percent":
                    from sonfack_sfk.agents.fibonacci import compute_fib

                    fib = compute_fib(signal, window)
                    if fib.high is None or fib.low is None or fib.level_786 is None:
                        cash += POSITION_SIZE_USDT
                        del pending[symbol]
                        continue
                    span = fib.high - fib.low
                    if params.exit_style == "fib_h":
                        tp = fib.high
                    elif params.exit_style == "fib_1272":
                        tp = fib.low + 1.272 * span
                    elif params.exit_style == "fib_1618":
                        tp = fib.low + 1.618 * span
                    else:
                        cash += POSITION_SIZE_USDT
                        continue
                    sl = fib.level_786
                    if tp <= entry or sl >= entry:
                        cash += POSITION_SIZE_USDT
                        del pending[symbol]
                        continue
                positions[symbol] = {
                    "qty": qty,
                    "entry": entry,
                    "quote": POSITION_SIZE_USDT,
                    "opened_ms": t,
                    "sl": sl,
                    "tp": tp,
                    "sl_moved": False,
                    "entry_type": kind,
                }
                del pending[symbol]

            equity = cash
            for symbol, pos in positions.items():
                i = data.idx_m1[symbol].get(t)
                px = data.series_m1[symbol][i].close if i is not None else pos["entry"]
                equity += pos["qty"] * px
            peak = max(peak, equity)
            if peak:
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)

        # Clôture forcée en fin de fenêtre, au dernier cours connu.
        if times:
            last_t = times[-1]
            for symbol, pos in list(positions.items()):
                i = data.idx_m1[symbol].get(last_t)
                px = data.series_m1[symbol][i].close if i is not None else pos["entry"]
                proceeds = pos["qty"] * px
                fee_out = proceeds * FEE_RATE
                pnl = proceeds - pos["quote"] - fee_out
                cash += proceeds - fee_out
                trades.append(
                    Trade(
                        symbol=symbol,
                        entry_type=pos["entry_type"],
                        entry_ms=pos["opened_ms"],
                        exit_ms=last_t,
                        pnl=pnl,
                        reason="FIN_FENETRE",
                        hour_kuwait=datetime.fromtimestamp(pos["opened_ms"] / 1000.0, tz=KUWAIT).hour,
                    )
                )

    return summarize(params.name, trades, cash, max_dd)


def summarize(name: str, trades: list[Trade], cash: float, max_dd: float) -> dict:
    wins = [t.pnl for t in trades if t.pnl > 0]
    losses = [t.pnl for t in trades if t.pnl <= 0]
    gross_win = sum(wins)
    gross_loss = abs(sum(losses))
    pnl = sum(t.pnl for t in trades)
    by_reason: dict[str, dict] = {}
    for reason in sorted({t.reason for t in trades}):
        group = [t for t in trades if t.reason == reason]
        by_reason[reason] = {
            "trades": len(group),
            "pnl": round(sum(t.pnl for t in group), 4),
            "win_rate_pct": round(100.0 * sum(1 for t in group if t.pnl > 0) / len(group), 2),
        }
    by_type: dict[str, dict] = {}
    for kind in sorted({t.entry_type for t in trades}):
        group = [t for t in trades if t.entry_type == kind]
        by_type[kind] = {
            "trades": len(group),
            "pnl": round(sum(t.pnl for t in group), 4),
            "win_rate_pct": round(100.0 * sum(1 for t in group if t.pnl > 0) / len(group), 2) if group else 0.0,
            "avg_pnl": round(sum(t.pnl for t in group) / len(group), 4) if group else 0.0,
        }
    by_pair = {}
    for symbol in sorted({t.symbol for t in trades}):
        group = [t for t in trades if t.symbol == symbol]
        by_pair[symbol] = {
            "trades": len(group),
            "pnl": round(sum(t.pnl for t in group), 4),
            "win_rate_pct": round(100.0 * sum(1 for t in group if t.pnl > 0) / len(group), 2),
        }
    by_hour = {}
    for hour in range(24):
        group = [t for t in trades if t.hour_kuwait == hour]
        if not group:
            continue
        by_hour[str(hour)] = {
            "trades": len(group),
            "pnl": round(sum(t.pnl for t in group), 4),
            "win_rate_pct": round(100.0 * sum(1 for t in group if t.pnl > 0) / len(group), 2),
        }
    return {
        "name": name,
        "trades": len(trades),
        "win_rate_pct": round(100.0 * len(wins) / len(trades), 2) if trades else 0.0,
        "pnl_net_usdt": round(pnl, 4),
        "max_drawdown_pct": round(max_dd, 2),
        "profit_factor": round(gross_win / gross_loss, 3) if gross_loss else None,
        "avg_win_usdt": round(sum(wins) / len(wins), 4) if wins else 0.0,
        "avg_loss_usdt": round(sum(losses) / len(losses), 4) if losses else 0.0,
        "equity_finale": round(cash, 4),
        "sorties": by_reason,
        "entrees": by_type,
        "par_setup": by_type,
        "paires": by_pair,
        "heures_koweit": by_hour,
    }


def ms(year: int, month: int, day: int) -> int:
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp() * 1000)
