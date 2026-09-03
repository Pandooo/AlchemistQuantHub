"""Smoke test: ROE_TTM family via temp_matrix vs r109 baseline.

Compare new temp_matrix-based ROE_TTM computation against r109 score.parquet
for numerical consistency. Tests the last 20 trading days of r109 range.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
sys.path.insert(0, str(ROOT))

from quant_core.factor.runner import FactorRunner

R109_DIR = ROOT / "factor/research/panyue/legacy_single_factors_daily/rounds/r109/factors"

ROE_TTM_FAMILY = [
    "ROE_TTM",
    "ROE_TTM_YOY",
    "ROE_TTM_DELTA",
    "ROE_TTM_QOQ",
    "ROE_TTM_DELTA_Q",
    "ROE_TTM_YOY_DELTA_Q",
    "ROE_TTM_YOY_QOQ",
]


def load_r109_score(factor_name: str) -> pd.DataFrame:
    path = R109_DIR / factor_name / "score.parquet"
    if not path.exists():
        raise FileNotFoundError(f"r109 score not found: {path}")
    return pd.read_parquet(path)


_factor_module = None

def get_factor_class(factor_name: str):
    global _factor_module
    if _factor_module is None:
        spec = importlib.util.spec_from_file_location(
            "legacy_factor",
            ROOT / "factor/research/panyue/legacy_single_factors_daily/exploration/factor.py",
        )
        _factor_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_factor_module)
    cls = getattr(_factor_module, factor_name, None)
    if cls is None:
        raise ValueError(f"Factor class {factor_name} not found in module")
    return cls


def run_factor_new(factor_name: str, start: str, end: str) -> pd.DataFrame:
    factor_cls = get_factor_class(factor_name)
    runner = FactorRunner(
        user="panyue",
        factor_name=factor_name,
        close_field="ricequant_cn_eq_stock_quote_1d_close",
        adj_factor_field="ricequant_cn_eq_stock_quote_1d_adj_factor",
    )
    result = runner.run(
        factor=factor_cls,
        start=start,
        end=end,
        universe="all_market",
        skip_post={"final_neutralized", "industry_group_zscore",
                    "market_industry_neutralized", "market_neutralized",
                    "non_neutralized", "pct", "pct_nn"},
    )
    return result.factor_values


def compare(factor_name: str, new_df: pd.DataFrame, r109_df: pd.DataFrame) -> dict:
    new_idx = pd.to_datetime(new_df.index)
    r109_idx = pd.to_datetime(r109_df.index)
    new_df = new_df.set_index(new_idx)
    r109_df = r109_df.set_index(r109_idx)

    common_dates = new_df.index.intersection(r109_df.index)
    if len(common_dates) == 0:
        return {"factor": factor_name, "status": "NO_OVERLAP", "dates": 0}

    common_cols = new_df.columns.intersection(r109_df.columns)
    new_slice = new_df.loc[common_dates, common_cols]
    r109_slice = r109_df.loc[common_dates, common_cols]

    both_valid = new_slice.notna() & r109_slice.notna()
    n_valid = int(both_valid.sum().sum())

    if n_valid == 0:
        return {"factor": factor_name, "status": "NO_VALID_PAIRS", "dates": len(common_dates)}

    diff = (new_slice - r109_slice).abs()
    rel_diff = diff / r109_slice.abs().clip(lower=1e-10)

    max_abs_diff = float(diff[both_valid].max().max())
    max_rel_diff = float(rel_diff[both_valid].max().max())
    mean_abs_diff = float(diff[both_valid].stack().mean())
    corr_vals = []
    for dt in common_dates:
        s1 = new_slice.loc[dt].dropna()
        s2 = r109_slice.loc[dt].dropna()
        common = s1.index.intersection(s2.index)
        if len(common) > 10:
            corr_vals.append(float(s1[common].corr(s2[common])))
    mean_corr = np.mean(corr_vals) if corr_vals else float("nan")

    new_coverage = new_slice.notna().sum(axis=1)
    r109_coverage = r109_slice.notna().sum(axis=1)
    coverage_diff = (new_coverage - r109_coverage).abs()

    status = "PASS" if mean_abs_diff < 1e-3 and mean_corr > 0.9999 else "CHECK"
    if status != "PASS" and mean_abs_diff < 1e-2 and mean_corr > 0.999:
        status = "SOFT_PASS"

    return {
        "factor": factor_name,
        "status": status,
        "dates": len(common_dates),
        "n_valid_pairs": n_valid,
        "max_abs_diff": max_abs_diff,
        "max_rel_diff": max_rel_diff,
        "mean_abs_diff": mean_abs_diff,
        "mean_corr": float(mean_corr),
        "coverage_max_diff": int(coverage_diff.max()),
        "coverage_mean_diff": float(coverage_diff.mean()),
    }


def main():
    r109_sample = load_r109_score("ROE_TTM")
    all_dates = pd.to_datetime(r109_sample.index).sort_values()
    test_end = str(all_dates[-1].date())
    test_start = str(all_dates[-20].date())
    print(f"Smoke test range: {test_start} ~ {test_end} (20 days)")
    print(f"{'=' * 80}")

    results = []
    for fname in ROE_TTM_FAMILY:
        print(f"\n--- {fname} ---")
        try:
            r109_df = load_r109_score(fname)
        except FileNotFoundError as e:
            print(f"  SKIP (no r109 baseline): {e}")
            results.append({"factor": fname, "status": "SKIP"})
            continue
        try:
            new_df = run_factor_new(fname, test_start, test_end)
            res = compare(fname, new_df, r109_df)
            results.append(res)
            for k, v in res.items():
                if k == "factor":
                    continue
                print(f"  {k}: {v}")
        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
            results.append({"factor": fname, "status": "ERROR", "error": str(e)})

    print(f"\n{'=' * 80}")
    print("SUMMARY:")
    for r in results:
        print(f"  {r['factor']:30s} -> {r['status']}")

    all_pass = all(r["status"] in ("PASS", "SOFT_PASS", "SKIP") for r in results)
    print(f"\nOverall: {'ALL PASS' if all_pass else 'ISSUES FOUND'}")
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
