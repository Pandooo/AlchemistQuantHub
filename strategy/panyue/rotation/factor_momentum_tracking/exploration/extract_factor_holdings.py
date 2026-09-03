"""Extract per-strategy factor selection history for Web display.

Reuses the ACTUAL strategy classes' `select_factors(T_idx)` (single source of
truth shared with handle_bar) — no standalone scoring reimplementation, so it
automatically covers all W1-W8 methods and never drifts from strategy.py.

For each R8_* strategy class: instantiate → prepare() → replay every rebalance
month → record the selected factors + their month-scores.

Output: rounds/r8/results/panel/selected_factors_{code}.csv
Columns: month_end, top_k (JSON list), top_k_sharpe (JSON dict)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROUND_DIR = STRATEGY_DIR / "rounds" / "r8"
PANEL_DIR = ROUND_DIR / "results" / "panel"
STRAT_DIR = ROUND_DIR / "strategies"
OUT_DIR = PANEL_DIR

CTX = {"spec_params": {"start_date": "2015-02-01", "end_date": "2026-06-11"}}


def _all_r8_classes():
    # Load sibling strategy.py by path (avoids name clash with `strategy` pkg).
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_r8_strategy_mod", Path(__file__).resolve().parent / "strategy.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    seen = {}
    for name in dir(m):
        if not name.startswith("R8_"):
            continue
        obj = getattr(m, name)
        code = getattr(obj, "strategy_code", None)
        if code and code not in seen:
            seen[code] = obj
    return seen


def extract_one(code: str, cls, lb_default: int = 12) -> int:
    """Replay select_factors for every rebalance month; write CSV. Returns rows."""
    inst = cls()
    inst.prepare(CTX)
    me = inst._me
    rebal_set = inst._rebal_set
    me_idx = inst._me_idx

    rows = []
    for T_idx in range(len(me)):
        date = me[T_idx]
        if date.normalize() not in rebal_set:
            continue
        if T_idx + 1 >= len(me):  # IC[t] needs ret[t+1]
            continue
        selected = inst.select_factors(T_idx)
        if not selected:
            continue
        top_k = list(selected.keys())
        top_k_sharpe = {f: round(float(v), 6) for f, v in selected.items()}
        rows.append({
            "month_end": str(me[T_idx].date()),
            "top_k": json.dumps(top_k, ensure_ascii=False),
            "top_k_sharpe": json.dumps(top_k_sharpe, ensure_ascii=False),
        })

    if not rows:
        return 0
    pd.DataFrame(rows).to_csv(OUT_DIR / f"selected_factors_{code}.csv", index=False)
    return len(rows)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="comma-separated codes; default all backtested")
    ap.add_argument("--force", action="store_true", help="overwrite existing CSVs")
    args = ap.parse_args()

    t0 = time.time()
    classes = _all_r8_classes()
    only = set(args.only.split(",")) if args.only else None

    # Only extract strategies that have a backtest dir (PASS)
    targets = []
    for code, cls in classes.items():
        if only and code not in only:
            continue
        if not (STRAT_DIR / code).exists():
            continue
        if not args.force and (OUT_DIR / f"selected_factors_{code}.csv").exists():
            continue
        targets.append((code, cls))

    print(f"Extracting factor holdings for {len(targets)} strategies "
          f"(shared IC cache warms on first) ...")
    ok = 0
    for i, (code, cls) in enumerate(targets, 1):
        try:
            n = extract_one(code, cls)
            ok += 1
            print(f"  [{i}/{len(targets)}] {code}: {n} months ({time.time()-t0:.0f}s)")
        except Exception as e:
            import traceback
            print(f"  [{i}/{len(targets)}] {code}: ERROR {type(e).__name__}: {e}")
            traceback.print_exc()

    print(f"\nDone: {ok}/{len(targets)} extracted, {time.time()-t0:.0f}s total")


if __name__ == "__main__":
    main()
