"""Category 3 ablation: 6 non-FAST growth/delta factors.

Re-test with Spearman rank correlation — prior tests used Pearson,
which is destroyed by extreme growth-rate outliers from PIT timing.

Factors:
  ROA_Q_DELTA, ROA_Q_DELTA_SLHTZB  → roa_q_delta (NP_PARENT_Q / TOTAL_ASSETS)
  ROE_Q_DELTA                       → roe_q_delta (NP_PARENT_Q / EQUITY_PARENT)
  SALE_G_YOY_SLHTZB                → sale_g_yoy  (OPER_REVENUE_Q cumulative YoY)
  SALE_Q_G_YOY_SLHTZB              → sale_q_g_yoy (OPER_REVENUE_Q quarterly YoY)
  NP_EX_TTM_ACCL_SLHTZB            → np_ex_ttm_accl (NP_DEDUCT TTM acceleration)
                                    + np_ex_ttm_accl_parent_minus_nonrec variant
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
TRANS_ROOT = Path.home() / "Downloads/trans"

_matrix_cache: dict[str, pd.DataFrame] = {}

def _load_matrix_raw(name: str) -> pd.DataFrame:
    if name not in _matrix_cache:
        path = MATRIX_DIR / f"{name}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"matrix {path} not found")
        _matrix_cache[name] = pd.read_parquet(path)
    return _matrix_cache[name]

SMOKE_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

# Matrix name constants (must match factor.py)
_M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
_M_NON_RECURRING_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_OPER_REVENUE_Q = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"


def _pit_slice(df: pd.DataFrame, T: str) -> pd.DataFrame:
    """PIT slice: keep ann_date <= T, then groupby biz_date keep last."""
    if not isinstance(df.index, pd.MultiIndex):
        return df[df.index <= T]
    ann_dates = df.index.get_level_values("ann_date")
    return df[ann_dates <= T]


def _load_data(deps: list[tuple[str, int]], date_str: str) -> dict[str, pd.DataFrame]:
    iso = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:]}"
    data = {}
    for field, _window in deps:
        raw = _load_matrix_raw(field)
        data[field] = _pit_slice(raw, iso)
    return data


def _last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(frame.index, pd.MultiIndex):
        return frame
    return frame.groupby(level="biz_date").last()


def _nth_latest_by_column(frame: pd.DataFrame, n: int):
    if isinstance(frame.index, pd.MultiIndex):
        frame = _last_visible_by_biz(frame)
    valid_mask = frame.notna()
    k = valid_mask.sum(axis=0)
    target = k - 1 - n
    target = target.clip(lower=0)
    vals = pd.Series(np.nan, index=frame.columns, dtype="float64")
    report_dates = pd.Series(pd.NaT, index=frame.columns)
    for col_idx, col in enumerate(frame.columns):
        t = int(target.iloc[col_idx])
        valid_rows = frame.index[valid_mask.iloc[:, col_idx]]
        if len(valid_rows) > t:
            idx = valid_rows[t]
            vals.iloc[col_idx] = frame.at[idx, col]
            report_dates.iloc[col_idx] = idx
    return vals, report_dates


def _calc_data_q_from_cumulative_at(data: dict, field: str, offset: int) -> pd.Series:
    frame = data[field]
    if isinstance(frame.index, pd.MultiIndex):
        frame = _last_visible_by_biz(frame)
    q0, q0_dates = _nth_latest_by_column(frame, offset)
    q1, _ = _nth_latest_by_column(frame, offset + 1)
    report_dates = pd.to_datetime(q0_dates)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    return _finite(out)


def _calc_ttm_from_cumulative_at(data: dict, field: str, offset: int) -> pd.Series:
    frame = data[field]
    if isinstance(frame.index, pd.MultiIndex):
        frame = _last_visible_by_biz(frame)
    q0, q0_dates = _nth_latest_by_column(frame, offset)
    q4, _ = _nth_latest_by_column(frame, offset + 4)
    year_ago, _ = _nth_latest_by_column(frame, offset + 3)
    report_dates = pd.to_datetime(q0_dates)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    is_annual = mmdd == 1231
    ttm = q0 - q4 + year_ago
    ttm[is_annual] = q0[is_annual]
    return _finite(ttm)


def _finite(s):
    if isinstance(s, pd.Series):
        return s.where(np.isfinite(s.to_numpy(dtype="float64", na_value=np.nan)))
    return s


def _calc_ratio_q(data, num_field, den_field, offset):
    numerator = _calc_data_q_from_cumulative_at(data, num_field, offset)
    den_frame = data[den_field]
    if isinstance(den_frame.index, pd.MultiIndex):
        den_frame = _last_visible_by_biz(den_frame)
    denominator, _ = _nth_latest_by_column(den_frame, offset)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite(numerator / denominator.where(denominator > 0.0))


def calc_roa_q_delta(data):
    return _finite(
        _calc_ratio_q(data, _M_NP_PARENT_Q, _M_TOTAL_ASSETS, 0)
        - _calc_ratio_q(data, _M_NP_PARENT_Q, _M_TOTAL_ASSETS, 4)
    )


def calc_roe_q_delta(data):
    return _finite(
        _calc_ratio_q(data, _M_NP_PARENT_Q, _M_EQUITY_PARENT, 0)
        - _calc_ratio_q(data, _M_NP_PARENT_Q, _M_EQUITY_PARENT, 4)
    )


def calc_sale_g_yoy(data):
    frame = data[_M_OPER_REVENUE_Q]
    if isinstance(frame.index, pd.MultiIndex):
        frame = _last_visible_by_biz(frame)
    q0, _ = _nth_latest_by_column(frame, 0)
    q4, _ = _nth_latest_by_column(frame, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((q0 - q4) / q4.abs())


def calc_sale_q_g_yoy(data):
    q0 = _calc_data_q_from_cumulative_at(data, _M_OPER_REVENUE_Q, 0)
    q4 = _calc_data_q_from_cumulative_at(data, _M_OPER_REVENUE_Q, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _finite((q0 - q4) / q4.abs())


def _calc_accl_from_series(quarters: list[pd.Series]) -> pd.Series:
    g = []
    for i in range(1, len(quarters)):
        prev = quarters[i - 1]
        curr = quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_finite((curr - prev) / prev.abs()))
    latest_g = g[-1]
    frame = pd.concat(g, axis=1)
    mean_g = frame.mean(axis=1, skipna=True)
    std_g = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest_g - mean_g) / std_g.where(std_g > 0)
    z[cnt < 3] = np.nan
    return _finite(z)


def calc_np_ex_ttm_accl(data):
    quarters = [_calc_ttm_from_cumulative_at(data, _M_NP_DEDUCT, offset) for offset in (3, 2, 1, 0)]
    return _calc_accl_from_series(quarters)


def calc_np_ex_ttm_accl_parent_minus_nonrec(data):
    def _ttm_parent_minus_nonrec(offset):
        ttm_np = _calc_ttm_from_cumulative_at(data, _M_NP_PARENT_Q, offset)
        ttm_nonrec = _calc_ttm_from_cumulative_at(data, _M_NON_RECURRING_PNL, offset)
        return _finite(ttm_np - ttm_nonrec)
    quarters = [_ttm_parent_minus_nonrec(offset) for offset in range(8)]
    g = []
    for i in range(1, len(quarters)):
        prev = quarters[i - 1]
        curr = quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_finite((curr - prev) / prev.abs()))
    latest_g = g[-1]
    frame = pd.concat(g, axis=1)
    mean_g = frame.mean(axis=1, skipna=True)
    std_g = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest_g - mean_g) / std_g.where(std_g > 0)
    z[cnt < 3] = np.nan
    return _finite(z)


def read_legacy(factor_code: str, scope: str, date: str) -> pd.Series:
    path = TRANS_ROOT / factor_code / scope / f"{date}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, header=None, names=["symbol", "value"])
    s = pd.to_numeric(df["value"], errors="coerce")
    s.index = df["symbol"].astype(str)
    return s


FACTOR_CONFIGS = [
    {
        "factor_code": "ROA_Q_DELTA",
        "calc_fn": calc_roa_q_delta,
        "deps": [(_M_NP_PARENT_Q, 6), (_M_TOTAL_ASSETS, 5)],
        "scope": "n_raw",
    },
    {
        "factor_code": "ROA_Q_DELTA_SLHTZB",
        "calc_fn": calc_roa_q_delta,
        "deps": [(_M_NP_PARENT_Q, 6), (_M_TOTAL_ASSETS, 5)],
        "scope": "n_raw",
    },
    {
        "factor_code": "ROE_Q_DELTA",
        "calc_fn": calc_roe_q_delta,
        "deps": [(_M_NP_PARENT_Q, 6), (_M_EQUITY_PARENT, 5)],
        "scope": "n_raw",
    },
    {
        "factor_code": "SALE_G_YOY_SLHTZB",
        "calc_fn": calc_sale_g_yoy,
        "deps": [(_M_OPER_REVENUE_Q, 5)],
        "scope": "n_raw",
    },
    {
        "factor_code": "SALE_Q_G_YOY_SLHTZB",
        "calc_fn": calc_sale_q_g_yoy,
        "deps": [(_M_OPER_REVENUE_Q, 6)],
        "scope": "n_raw",
    },
    {
        "factor_code": "NP_EX_TTM_ACCL_SLHTZB",
        "calc_fn": calc_np_ex_ttm_accl,
        "deps": [(_M_NP_DEDUCT, 10)],
        "scope": "n_raw",
        "alt_calc_fn": calc_np_ex_ttm_accl_parent_minus_nonrec,
        "alt_deps": [(_M_NP_PARENT_Q, 15), (_M_NON_RECURRING_PNL, 15)],
    },
]


def main():
    results = []
    for cfg in FACTOR_CONFIGS:
        fc = cfg["factor_code"]
        print(f"\n{'='*60}")
        print(f"  {fc}")
        print(f"{'='*60}")

        for date in SMOKE_DATES:
            legacy = read_legacy(fc, cfg["scope"], date)
            if legacy.empty:
                print(f"  {date}: SKIP (no legacy data)")
                continue

            data = _load_data(cfg["deps"], date)
            aqh = cfg["calc_fn"](data)

            common = legacy.index.intersection(aqh.dropna().index)
            if len(common) < 30:
                print(f"  {date}: SKIP (overlap={len(common)})")
                continue

            l = legacy.loc[common].astype(float)
            a = aqh.loc[common].astype(float)
            mask = l.notna() & a.notna() & np.isfinite(l) & np.isfinite(a)
            l, a = l[mask], a[mask]

            if len(l) < 30:
                print(f"  {date}: SKIP (valid={len(l)})")
                continue

            pearson = l.corr(a)
            spearman, _ = spearmanr(l, a)
            far = (a - l).abs().gt(1e-4).sum()

            results.append({
                "factor": fc, "date": date, "pearson": pearson,
                "spearman": spearman, "n": len(l), "far": far,
                "variant": "primary",
            })
            p_flag = "✓" if pearson >= 0.90 else "✗"
            s_flag = "✓" if spearman >= 0.90 else "✗"
            print(f"  {date}: n={len(l):4d}  pearson={pearson:+.4f} {p_flag}  spearman={spearman:+.4f} {s_flag}  far={far}")

        # Alt variant for NP_EX_TTM_ACCL
        if "alt_calc_fn" in cfg:
            print(f"\n  --- ALT: parent_minus_nonrec ---")
            for date in SMOKE_DATES:
                legacy = read_legacy(fc, cfg["scope"], date)
                if legacy.empty:
                    continue
                data = _load_data(cfg["alt_deps"], date)
                aqh = cfg["alt_calc_fn"](data)

                common = legacy.index.intersection(aqh.dropna().index)
                if len(common) < 30:
                    continue

                l = legacy.loc[common].astype(float)
                a = aqh.loc[common].astype(float)
                mask = l.notna() & a.notna() & np.isfinite(l) & np.isfinite(a)
                l, a = l[mask], a[mask]
                if len(l) < 30:
                    continue

                pearson = l.corr(a)
                spearman, _ = spearmanr(l, a)
                far = (a - l).abs().gt(1e-4).sum()

                results.append({
                    "factor": fc, "date": date, "pearson": pearson,
                    "spearman": spearman, "n": len(l), "far": far,
                    "variant": "parent_minus_nonrec",
                })
                p_flag = "✓" if pearson >= 0.90 else "✗"
                s_flag = "✓" if spearman >= 0.90 else "✗"
                print(f"  {date}: n={len(l):4d}  pearson={pearson:+.4f} {p_flag}  spearman={spearman:+.4f} {s_flag}  far={far}")

    # Summary
    df = pd.DataFrame(results)
    print(f"\n\n{'='*80}")
    print("  SUMMARY — Spearman rank correlation")
    print(f"{'='*80}")
    for fc in df["factor"].unique():
        for variant in df[df["factor"] == fc]["variant"].unique():
            sub = df[(df["factor"] == fc) & (df["variant"] == variant)]
            spear = sub["spearman"]
            pear = sub["pearson"]
            n_pass_s = (spear >= 0.90).sum()
            n_pass_p = (pear >= 0.90).sum()
            label = f"{fc}" if variant == "primary" else f"{fc} [{variant}]"
            print(f"\n  {label}:")
            print(f"    Pearson:  min={pear.min():+.4f}  median={pear.median():+.4f}  pass={n_pass_p}/{len(pear)}")
            print(f"    Spearman: min={spear.min():+.4f}  median={spear.median():+.4f}  pass={n_pass_s}/{len(spear)}")

    # Save
    out_path = Path(__file__).parent / "ablation_cat3_results.csv"
    df.to_csv(out_path, index=False)
    print(f"\n  Results saved to {out_path}")


if __name__ == "__main__":
    main()
