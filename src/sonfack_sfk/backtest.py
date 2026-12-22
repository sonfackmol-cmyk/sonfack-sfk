"""Backtest Fibonacci V3 avec les mêmes modules d'agents, frais 0,1 % par ordre et glissement 0,05 %.

Les archives data.binance.vision fournissent les bougies, pas le carnet
historique. Les contrôles spread et profondeur du FILTRE sont donc
inapplicables hors ligne ; ils restent actifs en live. Tous les autres
seuils sont identiques.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from sonfack_sfk.agents.filtre import evaluate as filtre_eval
from sonfack_sfk.agents.marche import evaluate as marche_eval
from sonfack_sfk.agents.maitre import evaluate as maitre_eval
from sonfack_sfk.agents.risque import RiskState, evaluate as risque_eval, pause_after_close
from sonfack_sfk.agents.scout import evaluate as scout_eval, volume_ratio
from sonfack_sfk.agents.fibonacci import evaluate as fib_eval, tracking_done
from sonfack_sfk.agents.sortie import sl_price, tp_price, trailed_sl_price
from sonfack_sfk.agents.tendance import evaluate as tendance_eval

from sonfack_sfk.config import (
    BACKTEST_SLIPPAGE,
    BOT_CAPITAL_USDT,
    DAILY_TARGET_USDT,
    FEE_RATE,
    FILTER_MAX_SPREAD_PCT,
    FILTER_MIN_ASK_USDT,
    KUWAIT_TZ,
    POSITION_SIZE_USDT,
)
from sonfack_sfk.models import BookTop, Candle, Signal

ROOT = Path(__file__).resolve().parents[2]
KLINE_DIR = ROOT / "data" / "klines"
KUWAIT = ZoneInfo(KUWAIT_TZ)


def load_csv(path: Path) -> list[Candle]:
    candles: list[Candle] = []
    if not path.exists():
        return candles
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            row = line.split(",")
            if not row or not row[0].isdigit():
                continue
            open_time = int(row[0])
            close_time = int(row[6])
            # data.binance.vision publie désormais des microsecondes
            if open_time > 10**14:
                open_time //= 1000
                close_time //= 1000
            candles.append(
                Candle(
                    open_time=open_time,
                    open=float(row[1]),
                    high=float(row[2]),
                    low=float(row[3]),
                    close=float(row[4]),
                    volume=float(row[5]),
                    close_time=close_time,
                    quote_volume=float(row[7]) if len(row) > 7 else 0.0,
                    closed=True,
                )
            )
    candles.sort(key=lambda c: c.open_time)
    # dédoublonne
    uniq = []
    seen = set()
    for c in candles:
        if c.open_time in seen:
            continue
        seen.add(c.open_time)
        uniq.append(c)
    return uniq


def kuwait_day(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000.0, tz=KUWAIT).strftime("%Y-%m-%d")


def resample(candles: list[Candle], minutes: int) -> list[Candle]:
    if not candles:
        return []
    bucket_ms = minutes * 60 * 1000
    out: list[Candle] = []
    cur: list[Candle] = []
    cur_bucket = None
    for c in candles:
        bucket = c.open_time - (c.open_time % bucket_ms)
        if cur_bucket is None:
            cur_bucket = bucket
        if bucket != cur_bucket:
            out.append(_merge(cur, cur_bucket, bucket_ms))
            cur = [c]
            cur_bucket = bucket
        else:
            cur.append(c)
    if cur and cur_bucket is not None:
        out.append(_merge(cur, cur_bucket, bucket_ms))
    return out


def _merge(group: list[Candle], open_time: int, bucket_ms: int) -> Candle:
    return Candle(
        open_time=open_time,
        open=group[0].open,
        high=max(c.high for c in group),
        low=min(c.low for c in group),
        close=group[-1].close,
        volume=sum(c.volume for c in group),
        close_time=open_time + bucket_ms - 1,
        quote_volume=sum(c.quote_volume for c in group),
        closed=True,
    )


@dataclass
class BTPosition:
    symbol: str
    qty: float
    entry: float
    quote: float
    fee_in: float
    opened_ms: int
    sl: float
    tp: float
    sl_moved: bool = False
    setup: str = ""


@dataclass
class Stats:
    trades: int = 0
    wins: int = 0
    pnl: float = 0.0
    equity_curve: list[float] = field(default_factory=list)
    max_dd: float = 0.0
    rejections: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    rejection_reasons: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    setups: dict[str, dict[str, float]] = field(default_factory=lambda: defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0}))
    exits: dict[str, dict[str, float]] = field(default_factory=lambda: defaultdict(lambda: {"trades": 0, "pnl": 0.0}))
    gross_win: float = 0.0
    gross_loss: float = 0.0


def _ms(year: int, month: int, day: int) -> int:
    return int(datetime(year, month, day, tzinfo=timezone.utc).timestamp() * 1000)


def run_backtest(
    symbols: Optional[list[str]] = None,
    start_ms: Optional[int] = None,
    end_ms: Optional[int] = None,
    label: str = "6 mois",
) -> dict:
    meme = json.loads((ROOT / "data" / "meme_coins.json").read_text())["symbols"]
    symbols = symbols or meme
    series_m1 = {s: load_csv(KLINE_DIR / f"{s}-1m.csv") for s in symbols}
    series_m5 = {s: resample(series_m1[s], 5) for s in symbols}
    series_m15 = {s: resample(series_m1[s], 15) for s in symbols}
    symbols = [s for s in symbols if len(series_m1[s]) > 100]
    if not symbols:
        raise RuntimeError("Klines manquantes. Lancer scripts/download_klines.py")

    idx_m1 = {s: {c.open_time: i for i, c in enumerate(series_m1[s])} for s in symbols}
    times = sorted({c.open_time for s in symbols for c in series_m1[s]})
    print(f"backtest: {len(symbols)} paires, {len(times)} horodatages M1, Fibonacci V3", flush=True)
    # fenêtre 6 mois déjà dans les fichiers téléchargés

    cash = BOT_CAPITAL_USDT
    positions: dict[str, BTPosition] = {}
    pending: dict[str, Signal] = {}
    stats = Stats()
    daily_pnl = 0.0
    day = kuwait_day(times[0])
    consecutive = 0
    pause_until = 0
    stopped = False
    target = False
    peak = cash

    m5_ptr = {s: 0 for s in symbols}
    m15_ptr = {s: 0 for s in symbols}
    def closed_until(series: list[Candle], ptr: int, t: int) -> int:
        while ptr + 1 < len(series) and series[ptr + 1].close_time <= t:
            ptr += 1
        return ptr

    for step, t in enumerate(times):
        if start_ms is not None and t < start_ms:
            continue
        if end_ms is not None and t >= end_ms:
            break
        if step and step % 20000 == 0:
            print(f"backtest progress {step}/{len(times)} trades={stats.trades} pnl={stats.pnl:.2f}", flush=True)
        dkey = kuwait_day(t)
        if dkey != day:
            day = dkey
            daily_pnl = 0.0
            consecutive = 0
            pause_until = 0
            stopped = False
            target = False

        # sorties d'abord
        for symbol in list(positions):
            i = idx_m1[symbol].get(t)
            if i is None:
                continue
            candle = series_m1[symbol][i]
            pos = positions[symbol]
            exit_px = None
            reason = ""
            # SL / TP intra-bougie : SL prioritaire si les deux touchés
            if candle.low <= pos.sl:
                exit_px = pos.sl * (1.0 - BACKTEST_SLIPPAGE)
                reason = "SL"
            elif candle.high >= pos.tp:
                exit_px = pos.tp * (1.0 - BACKTEST_SLIPPAGE)
                reason = "TP"
            elif t - pos.opened_ms >= 15 * 60 * 1000:
                exit_px = candle.close * (1.0 - BACKTEST_SLIPPAGE)
                reason = "15 min"
            else:
                gain = (candle.high / pos.entry - 1.0) * 100.0
                if (not pos.sl_moved) and gain >= 1.5:
                    pos.sl = trailed_sl_price(pos.entry)
                    pos.sl_moved = True
            if exit_px is not None:
                if reason == "SL" and pos.sl_moved:
                    reason = "SL_SUIVI"
                elif reason == "15 min":
                    reason = "TIMEOUT_15M"
                proceeds = pos.qty * exit_px
                fee_out = proceeds * FEE_RATE
                # Le notionnel de 20 USDT a déjà payé les frais d'entrée (quantité réduite).
                # Les retrancher une seconde fois fausserait le PnL net.
                pnl = proceeds - pos.quote - fee_out
                cash += proceeds - fee_out
                daily_pnl += pnl
                stats.pnl += pnl
                stats.trades += 1
                if pnl > 0:
                    stats.wins += 1
                    stats.gross_win += pnl
                elif pnl < 0:
                    stats.gross_loss += -pnl
                bucket_exit = stats.exits[reason]
                bucket_exit["trades"] += 1
                bucket_exit["pnl"] += pnl
                bucket = stats.setups[pos.setup or "?"]
                bucket["trades"] += 1
                bucket["pnl"] += pnl
                if pnl > 0:
                    bucket["wins"] += 1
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

        # scout parallèle
        scored = []
        for symbol in symbols:
            i = idx_m1[symbol].get(t)
            if i is None or i < 21:
                continue
            window = series_m1[symbol][max(0, i - 40) : i + 1]
            v = scout_eval(symbol, window)
            if v.yes:
                ratio = volume_ratio(window) or 0.0
                scored.append((ratio, symbol, i, window))
                stats.rejections["SCOUT_SIGNAUX"] += 1
        scored.sort(reverse=True)
        for ratio, symbol, i, window in scored:
            if symbol in positions or symbol in pending:
                continue
            if start_ms is not None and t < start_ms:
                continue
            if end_ms is not None and t >= end_ms:
                continue
            pending[symbol] = Signal(
                symbol=symbol,
                candle=window[-1],
                volume_ratio=ratio,
                created_ms=t,
            )

        # entrées
        for symbol, signal in list(pending.items()):
            i = idx_m1[symbol].get(t)
            if i is None:
                continue
            window = series_m1[symbol][max(0, i - 200) : i + 1]
            after = 0
            for c in window:
                if c.open_time > signal.candle.open_time:
                    after += 1
            if after == 0:
                continue
            if tracking_done(signal, window):
                stats.rejections["FIBONACCI"] += 1
                del pending[symbol]
                continue
            v_fib = fib_eval(signal, window)
            if not v_fib.yes:
                continue

            candle = series_m1[symbol][i]
            signal.entry_close = candle.close
            # volume 24h = somme quote_volume des 1440 dernières M1
            start = max(0, i - 1439)
            qv = sum(c.quote_volume or c.volume * c.close for c in series_m1[symbol][start : i + 1])
            price_15 = series_m1[symbol][i - 15].close if i >= 15 else None
            # Carnet historique absent : on ne peut pas inventer spread/profondeur.
            # On passe un carnet neutre documenté, les autres seuils restent exacts.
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
            changes = []
            for watched in symbols:
                wi = idx_m1[watched].get(t)
                if wi is None or wi < 15:
                    changes.append(None)
                    continue
                prev = series_m1[watched][wi - 15].close
                now_px = series_m1[watched][wi].close
                changes.append((now_px / prev - 1.0) * 100.0 if prev else None)
            v_marche = marche_eval(changes)
            m5_ptr[symbol] = closed_until(series_m5[symbol], m5_ptr[symbol], t + 60_000)
            m15_ptr[symbol] = closed_until(series_m15[symbol], m15_ptr[symbol], t + 60_000)
            v_tendance = tendance_eval(
                symbol,
                series_m5[symbol][max(0, m5_ptr[symbol] - 200) : m5_ptr[symbol] + 1],
                series_m15[symbol][max(0, m15_ptr[symbol] - 200) : m15_ptr[symbol] + 1],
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
                entry_close=signal.entry_close,
                last_price=candle.close,
            )
            if not v_maitre.yes:
                if v_maitre.rule == "prix > 0,3 % au-dessus de la clôture d'entrée":
                    stats.rejections["MAÎTRE"] += 1
                    del pending[symbol]
                    continue
                for v in (v_filtre, v_marche, v_tendance, v_fib, v_risque, v_maitre):
                    if not v.yes:
                        stats.rejections[v.agent] += 1
                        stats.rejection_reasons[f"{v.agent}: {v.reason.split(':')[-1].strip()[:80]}"] += 1
                # FIBONACCI a dit ENTRÉE mais un autre agent refuse : le signal reste suivi.
                continue
            # achat
            entry = candle.close * (1.0 + BACKTEST_SLIPPAGE)
            fee_in = POSITION_SIZE_USDT * FEE_RATE
            qty = (POSITION_SIZE_USDT - fee_in) / entry
            cash -= POSITION_SIZE_USDT
            positions[symbol] = BTPosition(
                symbol=symbol,
                qty=qty,
                entry=entry,
                quote=POSITION_SIZE_USDT,
                fee_in=fee_in,
                opened_ms=t,
                sl=sl_price(entry),
                tp=tp_price(entry),
                setup="FIB",
            )
            signal.bought = True
            del pending[symbol]

        equity = cash + sum(
            p.qty * (series_m1[p.symbol][idx_m1[p.symbol][t]].close if t in idx_m1[p.symbol] else p.entry)
            for p in positions.values()
        )
        peak = max(peak, equity)
        dd = (peak - equity) / peak * 100.0 if peak else 0.0
        stats.max_dd = max(stats.max_dd, dd)
        if step % 60 == 0:
            stats.equity_curve.append(equity)

    # Positions encore ouvertes en fin de fenêtre : clôture au dernier cours connu.
    for symbol, pos in list(positions.items()):
        series = series_m1[symbol]
        last = series[-1]
        if end_ms is not None:
            known = [c for c in series if c.open_time < end_ms]
            if known:
                last = known[-1]
        proceeds = pos.qty * last.close * (1.0 - BACKTEST_SLIPPAGE)
        fee_out = proceeds * FEE_RATE
        pnl = proceeds - pos.quote - fee_out
        cash += proceeds - fee_out
        stats.pnl += pnl
        stats.trades += 1
        if pnl > 0:
            stats.wins += 1
            stats.gross_win += pnl
        elif pnl < 0:
            stats.gross_loss += -pnl
        stats.exits["FIN_FENETRE"]["trades"] += 1
        stats.exits["FIN_FENETRE"]["pnl"] += pnl
        del positions[symbol]

    win_rate = (stats.wins / stats.trades * 100.0) if stats.trades else 0.0
    profit_factor = (stats.gross_win / stats.gross_loss) if stats.gross_loss else (999.0 if stats.gross_win else 0.0)
    if start_ms is not None and end_ms is not None:
        days = max(1.0, (end_ms - start_ms) / 86_400_000.0)
    elif times:
        days = max(1.0, (times[-1] - times[0]) / 86_400_000.0)
    else:
        days = 1.0
    trades_per_day = stats.trades / days
    gate = stats.pnl > 0 and profit_factor > 1.2 and stats.max_dd < 10
    report = {
        "periode": f"{label} (archives data.binance.vision, klines mainnet)",
        "strategie": "repli Fibonacci V3",
        "zone": "38,2–61,8 %",
        "glissement": "0,05 %",
        "note_demo": "La démo Binance n'a pas l'historique demandé. Backtest sur klines publiques mainnet.",
        "note_carnet": (
            "Le spread et la profondeur ne sont pas dans les klines historiques. "
            "Le backtest ne peut donc pas appliquer ces deux contrôles FILTRE. "
            "Il passe un carnet neutre documenté : spread 0,02 % et 4 000 USDT à la vente. "
            "Ces deux contrôles restent actifs en live. "
            f"Seuils live: spread > {FILTER_MAX_SPREAD_PCT} %, asks < {FILTER_MIN_ASK_USDT} USDT. "
            "Le contrôle Maître +0,3 % compare le prix de décision à la clôture d'entrée ; "
            "sur klines, la décision a lieu à cette clôture, donc l'écart est nul."
        ),
        "frais": "0,1 % par ordre",
        "jours": round(days, 2),
        "trades": stats.trades,
        "trades_par_jour": round(trades_per_day, 3),
        "win_rate_pct": round(win_rate, 2),
        "pnl_net_usdt": round(stats.pnl, 4),
        "max_drawdown_pct": round(stats.max_dd, 2),
        "profit_factor": round(profit_factor, 3),
        "gate": {
            "gain_net_positif": stats.pnl > 0,
            "profit_factor_sup_1_2": profit_factor > 1.2,
            "baisse_max_sous_10": stats.max_dd < 10,
            "passe": gate,
        },
        "sorties": {
            key: {"trades": int(val["trades"]), "pnl_net_usdt": round(val["pnl"], 4)}
            for key, val in sorted(stats.exits.items())
        },
        "equity_finale": round(cash, 4),
        "rejets_par_agent": dict(stats.rejections),
        "par_setup": {
            key: {
                "trades": int(val["trades"]),
                "wins": int(val["wins"]),
                "pnl_net_usdt": round(val["pnl"], 4),
                "win_rate_pct": round(100.0 * val["wins"] / val["trades"], 2) if val["trades"] else 0.0,
            }
            for key, val in sorted(stats.setups.items())
        },
        "symboles": symbols,
    }
    return report


def main() -> None:
    end_ms = _ms(2026, 12, 22)
    windows = (
        ("1_mois", _ms(2026, 11, 21), "1 mois 2026-11-21 → 2026-12-21"),
        ("2_mois", _ms(2026, 10, 21), "2 mois 2026-10-21 → 2026-12-21"),
        ("3_mois", _ms(2026, 9, 21), "3 mois 2026-09-21 → 2026-12-21"),
        ("6_mois", _ms(2026, 6, 21), "6 mois 2026-06-21 → 2026-12-21"),
    )
    periodes = {}
    for key, start_ms, label in windows:
        periodes[key] = run_backtest(start_ms=start_ms, end_ms=end_ms, label=label)
    report = {
        "strategie": "repli Fibonacci V3",
        "fin": "2026-12-21",
        "frais": "0,1 % par ordre",
        "glissement": "0,05 %",
        "note_carnet": periodes["6_mois"]["note_carnet"],
        "periodes": periodes,
        "gates": {key: value["gate"] for key, value in periodes.items()},
    }
    out = ROOT / "backtest_output"
    out.mkdir(exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
