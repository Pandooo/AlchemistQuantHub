"""Export stock + factor holdings for selected r9 strategies.

Picks: best-Sharpe + best-Calmar from r9_summary.json.

Output (project root):
  r9_stock_holdings.csv   — [index_code, trade_code, dt, weight]
  r9_factor_holdings.csv  — [index_code, factor_code, dt, weight]
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROUND_DIR = STRATEGY_DIR / "rounds" / "r9"
STRAT_DIR = ROUND_DIR / "strategies"
PANEL_DIR = ROUND_DIR / "results" / "panel"


def _pick_strategies():
    summary = json.loads(
        (ROUND_DIR / "results" / "r9_summary.json").read_text())
    strats = summary["strategies"]
    for s in strats:
        s["calmar"] = s["ann"] / abs(s["mdd"]) if s["mdd"] != 0 else 0
    best_sharpe = max(strats, key=lambda s: s["sharpe"])
    best_calmar = max(strats, key=lambda s: s["calmar"])
    return {
        best_sharpe["code"]: f"sharpe={best_sharpe['sharpe']:.3f}",
        best_calmar["code"]: f"calmar={best_calmar['calmar']:.3f}",
    }


def _load_strategy_module():
    spec = importlib.util.spec_from_file_location(
        "_strat_mod", Path(__file__).resolve().parent / "strategy.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _get_signal_dates(code: str, mod):
    """Return (monthly_signal_dates, weekly_signal_dates) for a strategy."""
    cls = getattr(mod, code)
    inst = cls()
    inst.prepare({"spec_params": {
        "start_date": "2020-01-01", "end_date": "2026-06-12"}})
    monthly = sorted(inst._rebal_set)
    weekly = sorted(inst._week_set)
    return monthly, weekly


def _extract_stock_holdings(code: str, monthly: list, weekly: list):
    """From positions.parquet, snapshot at T+1 after each signal date."""
    pos = pd.read_parquet(STRAT_DIR / code / "positions.parquet")
    pos.index = pd.to_datetime(pos.index).normalize()
    all_pos_dates = sorted(pos.index.unique())

    def _next_td(signal_date):
        for d in all_pos_dates:
            if d > signal_date:
                return d
        return None

    # weekly signals before first monthly are meaningless (no positions yet);
    # also deduplicate by T+1 exec date to avoid repeated snapshots.
    first_monthly = min(monthly) if monthly else None
    valid_weekly = [w for w in weekly if first_monthly and w > first_monthly]

    seen_exec = set()
    rows = []
    for sig in sorted(set(monthly) | set(valid_weekly)):
        exec_d = _next_td(sig)
        if exec_d is None or exec_d in seen_exec:
            continue
        seen_exec.add(exec_d)
        snap = pos.loc[exec_d].copy()
        if isinstance(snap, pd.Series):
            snap = snap.to_frame().T
        total_mv = snap["market_value"].sum()
        if total_mv <= 0:
            continue
        for _, r in snap.iterrows():
            rows.append({
                "index_code": code,
                "trade_code": r["order_book_id"],
                "dt": str(sig.date()) if hasattr(sig, "date") else str(sig),
                "weight": round(r["market_value"] / total_mv, 6),
            })
    return pd.DataFrame(rows)


def _extract_factor_holdings(code: str):
    """From selected_factors CSV, normalize scores to weights."""
    csv = PANEL_DIR / f"selected_factors_{code}.csv"
    if not csv.exists():
        print(f"  WARN: {csv.name} missing, run _r9_factor_holdings.py first")
        return pd.DataFrame()
    df = pd.read_csv(csv)
    rows = []
    for _, r in df.iterrows():
        scores = json.loads(r["top_k_score"])
        total = sum(abs(v) for v in scores.values()) or 1.0
        for fk, sc in scores.items():
            rows.append({
                "index_code": code,
                "factor_code": fk,
                "dt": r["month_end"],
                "weight": round(abs(sc) / total, 6),
            })
    return pd.DataFrame(rows)


def main():
    targets = _pick_strategies()
    print("Selected strategies:")
    for code, reason in targets.items():
        print(f"  {code} ({reason})")

    mod = _load_strategy_module()

    all_stock = []
    all_factor = []

    for code in targets:
        print(f"\n--- {code} ---")
        monthly, weekly = _get_signal_dates(code, mod)
        print(f"  signal dates: {len(monthly)} monthly + {len(weekly)} weekly")

        sdf = _extract_stock_holdings(code, monthly, weekly)
        print(f"  stock holdings: {len(sdf)} rows, "
              f"{sdf['dt'].nunique()} dates, "
              f"avg {len(sdf)/max(sdf['dt'].nunique(),1):.0f} stocks/date")
        all_stock.append(sdf)

        fdf = _extract_factor_holdings(code)
        print(f"  factor holdings: {len(fdf)} rows, "
              f"{fdf['dt'].nunique()} dates")
        all_factor.append(fdf)

    stock_out = pd.concat(all_stock, ignore_index=True)
    factor_out = pd.concat(all_factor, ignore_index=True)

    out_dir = ROUND_DIR / "results"
    stock_path = out_dir / "r9_stock_holdings.csv"
    factor_path = out_dir / "r9_factor_holdings.csv"

    stock_out.to_csv(stock_path, index=False)
    factor_out.to_csv(factor_path, index=False)

    print(f"\n=== Output ===")
    print(f"  {stock_path.relative_to(STRATEGY_DIR)}: "
          f"{len(stock_out)} rows ({stock_out['index_code'].nunique()} strategies)")
    print(f"  {factor_path.relative_to(STRATEGY_DIR)}: "
          f"{len(factor_out)} rows ({factor_out['index_code'].nunique()} strategies)")


if __name__ == "__main__":
    main()
