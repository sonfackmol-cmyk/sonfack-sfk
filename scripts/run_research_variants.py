#!/usr/bin/env python3
"""Compare des jeux de recherche. La stratégie live reste inchangée."""

from __future__ import annotations

import json
from pathlib import Path

from sonfack_sfk.research_backtest import ResearchParams, load_market, ms, run_research

ROOT = Path(__file__).resolve().parents[1]

# Jeux choisis après le diagnostic in-sample uniquement.
VARIANTS = [
    ResearchParams(name="original"),
    ResearchParams(name="tenue_60", exit_max_hold_min=60),
    ResearchParams(
        name="tp_sl_1pct_60",
        exit_tp_pct=1.0,
        exit_sl_pct=1.0,
        exit_trail_trigger_pct=0.6,
        exit_trail_sl_pct=0.2,
        exit_max_hold_min=60,
    ),
    ResearchParams(name="signal_5x_60", scout_volume_mult=5.0, exit_max_hold_min=60),
    ResearchParams(
        name="liquidite_20m_tp1",
        min_quote_volume_24h=20_000_000.0,
        exit_tp_pct=1.0,
        exit_sl_pct=1.0,
        exit_trail_trigger_pct=0.6,
        exit_trail_sl_pct=0.2,
        exit_max_hold_min=60,
    ),
]


def slim(report: dict) -> dict:
    keys = (
        "name",
        "trades",
        "win_rate_pct",
        "pnl_net_usdt",
        "max_drawdown_pct",
        "profit_factor",
        "avg_win_usdt",
        "avg_loss_usdt",
        "equity_finale",
        "sorties",
        "entrees",
        "par_setup",
    )
    return {k: report[k] for k in keys}


def main() -> None:
    data = load_market()
    windows = {
        "in_sample": (ms(2026, 6, 1), ms(2026, 10, 1)),
        "out_of_sample": (ms(2026, 10, 22), ms(2026, 12, 22)),
    }
    out = {"fenetres": {"in_sample": "2026-06-01 → 2026-09-30", "out_of_sample": "2026-10-22 → 2026-12-21"}, "resultats": {}}
    for params in VARIANTS:
        out["resultats"][params.name] = {}
        for window, (start, end) in windows.items():
            print(f"{params.name} {window}", flush=True)
            report = run_research(data, params, start, end)
            out["resultats"][params.name][window] = slim(report)
            print(
                json.dumps(
                    {k: report[k] for k in ("trades", "win_rate_pct", "pnl_net_usdt", "max_drawdown_pct", "profit_factor")},
                    ensure_ascii=False,
                ),
                flush=True,
            )
    dest = ROOT / "docs" / "strategy_research.json"
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"écrit {dest}", flush=True)


if __name__ == "__main__":
    main()
