"""
Corrected ablation for NP_TTM_G_ZSCORE_FAST_SLHTZB.

Previous batch2 script had WRONG TTM formula (q0+q4-q5 instead of q0+q1-q4
with fill logic). This script copies factor.py's _calc_ttm_from_cumulative_at
exactly, including the 7-offset fill logic matching WHF.
"""
import sys, json, pathlib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

LEGACY_ROOT = pathlib.Path.home() / "Downloads" / "trans"
MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")

M_NP = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
M_FORECAST_NP = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"

DATES = [
    "20150626","20150629","20150630","20150701","20150702",
    "20180626","20180627","20180628","20180629","20180702",
    "20200624","20200629","20200630","20200701","20200702",
    "20250626","20250627","20250630","20250701","20250702",
]

_matrix_cache: dict[str, pd.DataFrame] = {}

def load_matrix(name: str) -> pd.DataFrame:
    if name not in _matrix_cache:
        path = MATRIX_DIR / f"{name}.parquet"
        df = pd.read_parquet(path)
        if isinstance(df.index, pd.MultiIndex):
            arrays = [pd.to_datetime(df.index.get_level_values(i)) for i in range(df.index.nlevels)]
            df.index = pd.MultiIndex.from_arrays(arrays, names=df.index.names)
        else:
            df.index = pd.to_datetime(df.index)
        _matrix_cache[name] = df
    return _matrix_cache[name]


def pit_slice(matrix: pd.DataFrame, T: pd.Timestamp) -> pd.DataFrame:
    if isinstance(matrix.index, pd.MultiIndex) and matrix.index.nlevels == 2:
        ann = matrix.index.get_level_values("ann_date")
        return matrix.loc[ann <= T]
    else:
        return matrix.loc[matrix.index <= T]


def last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    if not isinstance(frame.index, pd.MultiIndex) or frame.index.nlevels != 2:
        return frame.apply(pd.to_numeric, errors="coerce").astype("float64")
    numeric = frame.apply(pd.to_numeric, errors="coerce").astype("float64").sort_index(kind="mergesort")
    filled = numeric.groupby(level="biz_date", sort=True).ffill()
    last = filled.groupby(level="biz_date", sort=True).tail(1)
    if last.empty:
        return pd.DataFrame(columns=frame.columns, dtype="float64")
    out = last.copy()
    out.index = pd.DatetimeIndex(out.index.get_level_values("biz_date"))
    out = out.sort_index()
    return out


def nth_latest_by_column(frame: pd.DataFrame, n: int = 0):
    if isinstance(frame.index, pd.MultiIndex) and frame.index.nlevels == 2:
        frame = last_visible_by_biz(frame)
    values = {}
    dates = {}
    for col in frame.columns:
        series = pd.to_numeric(frame[col], errors="coerce").dropna()
        if len(series) > n:
            values[col] = float(series.iloc[-1 - n])
            dates[col] = pd.Timestamp(series.index[-1 - n])
        else:
            values[col] = np.nan
            dates[col] = pd.NaT
    return pd.Series(values, dtype="float64"), pd.Series(dates)


def finite(s: pd.Series) -> pd.Series:
    out = s.copy()
    out[~np.isfinite(out.to_numpy(dtype="float64", na_value=np.nan))] = np.nan
    return out


def concat_fast_frames(*frames: pd.DataFrame) -> pd.DataFrame:
    valid = [f for f in frames if f is not None and not f.empty]
    if not valid:
        return pd.DataFrame(dtype="float64")
    columns = []
    seen = set()
    normalized = []
    for f in valid:
        for c in f.columns:
            if c not in seen:
                columns.append(c)
                seen.add(c)
        numeric = f.apply(pd.to_numeric, errors="coerce").astype("float64")
        numeric = numeric.dropna(axis=1, how="all")
        if not numeric.empty:
            normalized.append(numeric)
    if not normalized:
        return pd.DataFrame(columns=columns, dtype="float64")
    return pd.concat(normalized, axis=0).sort_index(kind="mergesort").reindex(columns=columns)


# ── CORRECT TTM matching factor.py _calc_ttm_from_cumulative_at ──

def calc_ttm_from_cumulative_at(frame: pd.DataFrame, offset: int) -> pd.Series:
    """Exact replica of factor.py _calc_ttm_from_cumulative_at with WHF fill logic."""
    biz_frame = last_visible_by_biz(frame)
    vals = []
    dates_list = []
    for idx in range(offset, offset + 7):
        value, report_date = nth_latest_by_column(biz_frame, idx)
        vals.append(value)
        dates_list.append(report_date)

    q0 = vals[0].fillna(0.0)
    q1, q2, q3, q4, q5, q6 = vals[1:]
    missing = [v.isna() for v in vals]
    mmdd = dates_list[0].dt.month * 100 + dates_list[0].dt.day
    out = pd.Series(np.nan, index=biz_frame.columns, dtype="float64")

    # Q1 (0331)
    is_q1 = mmdd == 331
    q4_filled = q4.copy()
    q1_filled = q1.copy()
    flag = is_q1 & missing[4]
    q4_filled[flag] = q3[flag] / 2.0
    flag = is_q1 & missing[4] & missing[3]
    q4_filled[flag] = q2[flag] / 3.0
    flag = is_q1 & missing[4] & missing[3] & missing[2]
    q4_filled[flag] = q1[flag] / 4.0
    flag = is_q1 & missing[1]
    q1_filled[flag] = q2[flag] / 3.0 * 4.0
    flag = is_q1 & missing[1] & missing[2]
    q1_filled[flag] = q3[flag] * 2.0
    flag = is_q1 & missing[1] & missing[2] & missing[3]
    q1_filled[flag] = q4[flag] * 4.0
    flag = is_q1 & missing[1] & missing[2] & missing[3] & missing[4]
    q1_filled[flag] = q0[flag] * 4.0
    q4_filled[flag] = q0[flag]
    out[is_q1] = q0[is_q1] + q1_filled[is_q1] - q4_filled[is_q1]

    # Q2 (0630)
    is_q2 = mmdd == 630
    q4_filled = q4.copy()
    q2_filled = q2.copy()
    flag = is_q2 & missing[4]
    q4_filled[flag] = q3[flag] / 3.0 * 2.0
    flag = is_q2 & missing[4] & missing[3]
    q4_filled[flag] = q5[flag] * 2.0
    flag = is_q2 & missing[4] & missing[3] & missing[5]
    q4_filled[flag] = q2[flag] / 2.0
    flag = is_q2 & missing[2]
    q2_filled[flag] = q3[flag] / 3.0 * 4.0
    flag = is_q2 & missing[2] & missing[3]
    q2_filled[flag] = q4[flag] * 2.0
    flag = is_q2 & missing[2] & missing[3] & missing[4]
    q2_filled[flag] = q5[flag] * 4.0
    flag = is_q2 & missing[2] & missing[3] & missing[4] & missing[5]
    q2_filled[flag] = q0[flag] * 2.0
    q4_filled[flag] = q0[flag]
    out[is_q2] = q0[is_q2] + q2_filled[is_q2] - q4_filled[is_q2]

    # Q3 (0930)
    is_q3 = mmdd == 930
    q4_filled = q4.copy()
    q3_filled = q3.copy()
    flag = is_q3 & missing[4]
    q4_filled[flag] = q3[flag] / 4.0 * 3.0
    flag = is_q3 & missing[4] & missing[3]
    q4_filled[flag] = q5[flag] / 2.0 * 3.0
    flag = is_q3 & missing[4] & missing[3] & missing[5]
    q4_filled[flag] = q6[flag] * 3.0
    flag = is_q3 & missing[3]
    q3_filled[flag] = q4[flag] / 3.0 * 4.0
    flag = is_q3 & missing[3] & missing[4]
    q3_filled[flag] = q5[flag] * 2.0
    flag = is_q3 & missing[3] & missing[4] & missing[5]
    q3_filled[flag] = q6[flag] * 4.0
    flag = is_q3 & missing[3] & missing[4] & missing[5] & missing[6]
    q3_filled[flag] = q0[flag] / 3.0 * 4.0
    q4_filled[flag] = q0[flag]
    out[is_q3] = q0[is_q3] + q3_filled[is_q3] - q4_filled[is_q3]

    # Q4 (1231)
    is_q4 = mmdd == 1231
    out[is_q4] = q0[is_q4]

    return finite(out)


def calc_ttm_growth_zscore(frame: pd.DataFrame) -> pd.Series:
    ttms = [calc_ttm_from_cumulative_at(frame, offset) for offset in range(9)]
    growths = [finite((ttms[i] - ttms[i+1]) / ttms[i+1].abs()) for i in range(8)]
    gframe = pd.concat(growths, axis=1)
    mean = gframe.mean(axis=1, skipna=True)
    std = gframe.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return finite((gframe.iloc[:, 0] - mean) / std)


def build_fast_np_frame(T: pd.Timestamp) -> pd.DataFrame:
    formal = pit_slice(load_matrix(M_NP), T)
    express = pit_slice(load_matrix(M_EXPRESS_NP), T)
    forecast = pit_slice(load_matrix(M_FORECAST_NP), T)
    return concat_fast_frames(formal, express, forecast)


def load_legacy(factor_code: str, date_str: str) -> pd.Series:
    path = LEGACY_ROOT / factor_code / "n_raw" / f"{date_str}.csv"
    df = pd.read_csv(path, index_col=0)
    col = df.columns[0] if len(df.columns) == 1 else "n_raw"
    series = pd.to_numeric(df[col], errors="coerce")
    series.index = series.index.astype(str).str.strip()
    return series


def decompose_drift(rq_series: pd.Series, legacy_series: pd.Series):
    rq = rq_series.copy()
    leg = legacy_series.copy()
    rq.index = rq.index.astype(str).str.strip()
    leg.index = leg.index.astype(str).str.strip()
    common = rq.index.intersection(leg.index)
    rq = rq.reindex(common).astype("float64")
    leg = leg.reindex(common).astype("float64")
    both_valid = rq.notna() & leg.notna()
    rq_v = rq[both_valid]
    leg_v = leg[both_valid]
    n_total = len(rq_v)
    if n_total < 10:
        return {"n_total": n_total, "spearman_all": np.nan, "error": "too few"}

    corr_all = spearmanr(rq_v, leg_v).statistic

    sign_rq = np.sign(rq_v)
    sign_leg = np.sign(leg_v)
    same_sign = sign_rq == sign_leg
    n_flip = int((~same_sign).sum())
    corr_no_flip = spearmanr(rq_v[same_sign], leg_v[same_sign]).statistic if same_sign.sum() >= 10 else np.nan

    rel_diff = ((rq_v - leg_v) / leg_v.abs().clip(lower=1e-6)).abs()
    exact_match = rel_diff < 0.01
    n_changed = int((~exact_match & same_sign).sum())
    corr_exact = spearmanr(rq_v[exact_match], leg_v[exact_match]).statistic if exact_match.sum() >= 10 else np.nan

    return {
        "n_total": n_total,
        "n_flip": n_flip,
        "pct_flip": round(n_flip / n_total * 100, 2),
        "n_changed": n_changed,
        "pct_changed": round(n_changed / n_total * 100, 2),
        "spearman_all": round(corr_all, 6),
        "spearman_no_flip": round(corr_no_flip, 6) if not np.isnan(corr_no_flip) else None,
        "spearman_exact": round(corr_exact, 6) if not np.isnan(corr_exact) else None,
    }


def main():
    code = "NP_TTM_G_ZSCORE_FAST_SLHTZB"
    print(f"Factor: {code}")
    print(f"Using CORRECT TTM with WHF fill logic + FAST notice_np source")
    print("="*60)

    results = []
    pass_count = 0
    for date_str in DATES:
        T = pd.Timestamp(date_str)
        try:
            frame = build_fast_np_frame(T)
            rq_vals = calc_ttm_growth_zscore(frame)
            leg_vals = load_legacy(code, date_str)
            decomp = decompose_drift(rq_vals, leg_vals)
            spear = decomp["spearman_all"]
            passed = spear >= 0.90 if not np.isnan(spear) else False
            if passed:
                pass_count += 1
            decomp["date"] = date_str
            decomp["pass_090"] = passed
            results.append(decomp)
            flag = "PASS" if passed else "FAIL"
            print(f"  {date_str}: Spearman={spear:.4f} [{flag}]  flip={decomp.get('n_flip','?')}({decomp.get('pct_flip','?')}%)  changed={decomp.get('n_changed','?')}({decomp.get('pct_changed','?')}%)", flush=True)
            if decomp.get("spearman_no_flip") is not None:
                print(f"           no_flip={decomp['spearman_no_flip']:.4f}  exact={decomp.get('spearman_exact', '?')}", flush=True)
        except Exception as e:
            import traceback
            print(f"  {date_str}: ERROR - {e}", flush=True)
            traceback.print_exc()
            results.append({"date": date_str, "error": str(e)})

    print(f"\nSummary: {pass_count}/{len(DATES)} PASS (≥0.90)")
    spearmans = [r["spearman_all"] for r in results if "spearman_all" in r and not np.isnan(r.get("spearman_all", np.nan))]
    if spearmans:
        print(f"Min={min(spearmans):.4f}  Median={np.median(spearmans):.4f}  Max={max(spearmans):.4f}")

    out_path = pathlib.Path(__file__).parent / "drift_ablation_np_ttm_zscore_fast_results.json"
    with open(out_path, "w") as f:
        json.dump({"code": code, "pass_count": pass_count, "total": len(DATES), "dates": results}, f, indent=2, default=str)
    print(f"Results saved to {out_path}")


if __name__ == "__main__":
    main()
