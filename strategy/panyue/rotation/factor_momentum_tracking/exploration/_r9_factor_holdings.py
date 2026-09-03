"""Extract per-strategy factor selection history + AI architecture family style
holdings for r9 (restricted AI factor pool).

Reuses strategy classes' `select_factors(T_idx)` — same single source of truth
as handle_bar and r8's extract_factor_holdings.py.

Outputs per strategy:
  1. selected_factors_{code}.csv   — month_end, top_k, top_k_score
  2. factor_style_holdings_{code}.csv — month_end, cnt_<family>, wt_<family>

Aggregate:
  3. factor_style_summary.json — cross-strategy avg family allocation + top freq factors
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

STRATEGY_DIR = Path(__file__).resolve().parents[1]
ROUND_DIR = STRATEGY_DIR / "rounds" / "r9"
STRAT_DIR = ROUND_DIR / "strategies"
OUT_DIR = ROUND_DIR / "results" / "panel"

CTX = {"spec_params": {"start_date": "2020-01-01", "end_date": "2026-06-12"}}

# ── AI architecture family mapping ──
# r9 pool is entirely other/internal_ai_*, so traditional category (value/
# momentum/...) doesn't apply. Group by underlying DL architecture instead.
FAMILIES: list[tuple[str, tuple[str, ...]]] = [
    ("Scores合成",      ("scores_",)),
    ("VAE-序列(东方)",  ("factorvae", "factorgcl", "_hist", "_tra")),
    ("Transformer",     ("attn", "ftrans")),
    ("RNN",             ("rnncomb", "rnnfund")),
    ("GRU",             ("gru", "agru")),
    ("Mamba",           ("mamba",)),
    ("CNN-Image",       ("fimage",)),
    ("其他DL",          ("dl_1",)),
]

FAMILY_NAMES = [f for f, _ in FAMILIES]


def _classify(fkey: str) -> str:
    slug = fkey.rsplit("/", 1)[-1].lower()
    for family, markers in FAMILIES:
        if any(m in slug for m in markers):
            return family
    return "其他DL"


def _all_r9_classes():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "_r9_strategy_mod", Path(__file__).resolve().parent / "strategy.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    seen = {}
    for name in dir(m):
        if not name.startswith("R9_"):
            continue
        obj = getattr(m, name)
        code = getattr(obj, "strategy_code", None)
        if code and code not in seen:
            seen[code] = obj
    return seen


def extract_one(code: str, cls) -> tuple[int, pd.DataFrame | None]:
    """Replay select_factors for every rebalance month; write factor holdings
    and factor style holdings CSVs. Returns (n_months, style_df_or_None)."""
    inst = cls()
    inst.prepare(CTX)
    me = inst._me
    rebal_set = inst._rebal_set

    rows_sel = []
    rows_style = []

    for T_idx in range(len(me)):
        date = me[T_idx]
        if date.normalize() not in rebal_set:
            continue
        if T_idx + 1 >= len(me):
            continue
        selected = inst.select_factors(T_idx)
        if not selected:
            continue

        month_end = str(me[T_idx].date())
        top_k = list(selected.keys())
        top_k_score = {f: round(float(v), 6) for f, v in selected.items()}
        rows_sel.append({
            "month_end": month_end,
            "top_k": json.dumps(top_k, ensure_ascii=False),
            "top_k_score": json.dumps(top_k_score, ensure_ascii=False),
        })

        # family breakdown
        family_cnt: dict[str, int] = defaultdict(int)
        family_wt: dict[str, float] = defaultdict(float)
        total_wt = sum(abs(v) for v in selected.values()) or 1.0
        for fk, sc in selected.items():
            fam = _classify(fk)
            family_cnt[fam] += 1
            family_wt[fam] += abs(sc) / total_wt

        row = {"month_end": month_end}
        for fam in FAMILY_NAMES:
            row[f"cnt_{fam}"] = family_cnt.get(fam, 0)
            row[f"wt_{fam}"] = round(family_wt.get(fam, 0.0), 4)
        rows_style.append(row)

    if not rows_sel:
        return 0, None

    pd.DataFrame(rows_sel).to_csv(
        OUT_DIR / f"selected_factors_{code}.csv", index=False)

    style_df = pd.DataFrame(rows_style)
    style_df.to_csv(
        OUT_DIR / f"factor_style_holdings_{code}.csv", index=False)

    return len(rows_sel), style_df


def build_summary(all_style: dict[str, pd.DataFrame]):
    """Cross-strategy average family allocation + factor frequency top-N."""
    avg_alloc = {}
    for fam in FAMILY_NAMES:
        vals = []
        for df in all_style.values():
            col = f"wt_{fam}"
            if col in df.columns:
                vals.append(df[col].mean())
        avg_alloc[fam] = round(sum(vals) / len(vals), 4) if vals else 0.0

    freq = Counter()
    for code in all_style:
        csv_path = OUT_DIR / f"selected_factors_{code}.csv"
        if not csv_path.exists():
            continue
        df = pd.read_csv(csv_path)
        for row_json in df["top_k"]:
            for fk in json.loads(row_json):
                freq[fk] += 1

    summary = {
        "avg_family_allocation": avg_alloc,
        "factor_frequency_top20": dict(freq.most_common(20)),
        "strategies_analyzed": list(all_style.keys()),
    }
    out = OUT_DIR / "factor_style_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None,
                    help="comma-separated codes; default = 4 champions + base")
    ap.add_argument("--all", action="store_true",
                    help="extract ALL backtested r9 strategies")
    ap.add_argument("--force", action="store_true",
                    help="overwrite existing CSVs")
    args = ap.parse_args()

    t0 = time.time()
    classes = _all_r9_classes()

    CHAMPIONS = [
        "R9_BLEND30_SW_K15_BM_W20",
        "R9_COMP_SW_K15_EWM2_BM_W20",
        "R9_COMP_SW_K10_EWM2_BM_W10_DD9",
        "R9_COMP_SW_K15_EWM2_BM",
        "R9_COMP_SW_K10_EWM2_BM_W10",
    ]

    if args.only:
        want = set(args.only.split(","))
    elif args.all:
        want = None
    else:
        want = set(CHAMPIONS)

    targets = []
    for code, cls in classes.items():
        if want and code not in want:
            continue
        if not (STRAT_DIR / code).exists():
            continue
        if not args.force and (OUT_DIR / f"selected_factors_{code}.csv").exists():
            continue
        targets.append((code, cls))

    if not targets:
        print("Nothing to extract (use --force to overwrite)")
        return

    print(f"Extracting r9 factor holdings for {len(targets)} strategies ...")
    all_style: dict[str, pd.DataFrame] = {}
    ok = 0
    for i, (code, cls) in enumerate(targets, 1):
        try:
            n, style_df = extract_one(code, cls)
            ok += 1
            if style_df is not None:
                all_style[code] = style_df
            print(f"  [{i}/{len(targets)}] {code}: {n} months "
                  f"({time.time()-t0:.0f}s)")
        except Exception as e:
            import traceback
            print(f"  [{i}/{len(targets)}] {code}: ERROR {type(e).__name__}: {e}")
            traceback.print_exc()

    if all_style:
        summary = build_summary(all_style)
        print(f"\nFamily allocation (cross-strategy avg):")
        for fam, wt in summary["avg_family_allocation"].items():
            print(f"  {fam:16s}: {wt:.1%}")
        print(f"\nTop-10 most selected factors:")
        for fk, cnt in list(summary["factor_frequency_top20"].items())[:10]:
            print(f"  {fk:50s}: {cnt}")

    print(f"\nDone: {ok}/{len(targets)} extracted, {time.time()-t0:.0f}s total")


if __name__ == "__main__":
    main()
