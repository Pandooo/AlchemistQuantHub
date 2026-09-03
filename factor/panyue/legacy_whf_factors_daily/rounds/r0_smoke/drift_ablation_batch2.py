"""
Batch 2 version-drift ablation for 5 factors.

Factors:
  FAST (formal + express + forecast NP merged):
    1. NP_Q_G_YOY_FAST_SLHTZB      — fast_growth_q_yoy(notice_np)
    2. NP_TTM_G_ZSCORE_FAST_SLHTZB  — fast_ttm_growth_zscore(notice_np)
  Formal-only:
    3. ROA_Q_DELTA_SLHTZB           — ratio_q_delta(NP, TA)
    4. SALE_G_YOY_SLHTZB            — growth_yoy(OPER_REV)
    5. SALE_Q_G_YOY_SLHTZB          — growth_q_yoy(OPER_REV)

For each: compute from current RQ PIT data, compare against legacy CSVs,
run three-level drift decomposition (all → no_flip → exact_match).
"""
import sys, json, pathlib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

LEGACY_ROOT = pathlib.Path.home() / "Downloads" / "trans"
MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")

# ── Matrix names ──
M_NP = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_OR = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
M_TA = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
M_EXPRESS_NP = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
M_FORECAST_NP = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"

DATES = [
    "20150626","20150629","20150630","20150701","20150702",
    "20180626","20180627","20180628","20180629","20180702",
    "20200624","20200629","20200630","20200701","20200702",
    "20250626","20250627","20250630","20250701","20250702",
]

FACTORS = [
    {"code": "NP_Q_G_YOY_FAST_SLHTZB",     "type": "fast", "formula": "fast_growth_q_yoy",       "source": "notice_np"},
    {"code": "NP_TTM_G_ZSCORE_FAST_SLHTZB", "type": "fast", "formula": "fast_ttm_growth_zscore",  "source": "notice_np"},
    {"code": "ROA_Q_DELTA_SLHTZB",          "type": "formal", "formula": "ratio_q_delta_np_ta"},
    {"code": "SALE_G_YOY_SLHTZB",           "type": "formal", "formula": "growth_yoy_or"},
    {"code": "SALE_Q_G_YOY_SLHTZB",         "type": "formal", "formula": "growth_q_yoy_or"},
]

# ── Load matrix with PIT slice ──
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
        visible = matrix.loc[ann <= T]
        if visible.empty:
            return pd.DataFrame(dtype="float64")
        return visible
    else:
        return matrix.loc[matrix.index <= T]


# ── Core PIT financial functions (mirroring factor.py) ──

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


def calc_data_q_at(frame: pd.DataFrame, offset: int) -> pd.Series:
    biz_frame = last_visible_by_biz(frame)
    q0, report_dates = nth_latest_by_column(biz_frame, offset)
    q1, _ = nth_latest_by_column(biz_frame, offset + 1)
    mmdd = report_dates.dt.month * 100 + report_dates.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    return finite(out)


def finite(s: pd.Series) -> pd.Series:
    out = s.copy()
    out[~np.isfinite(out.to_numpy(dtype="float64", na_value=np.nan))] = np.nan
    return out


def calc_ttm_at(frame: pd.DataFrame, offset: int) -> pd.Series:
    biz_frame = last_visible_by_biz(frame)
    q0, rd0 = nth_latest_by_column(biz_frame, offset)
    q1, _ = nth_latest_by_column(biz_frame, offset + 1)
    q4, _ = nth_latest_by_column(biz_frame, offset + 4)
    q5, _ = nth_latest_by_column(biz_frame, offset + 5)
    mmdd = rd0.dt.month * 100 + rd0.dt.day
    is_q4 = mmdd == 1231
    out = q0 - q1 + q4 - q5 + q1
    out[is_q4] = q0[is_q4]
    return finite(out)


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


# ── Factor formulas ──

def calc_growth_yoy(frame: pd.DataFrame) -> pd.Series:
    q0, _ = nth_latest_by_column(last_visible_by_biz(frame), 0)
    q4, _ = nth_latest_by_column(last_visible_by_biz(frame), 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return finite((q0 - q4) / q4.abs())


def calc_growth_q_yoy(frame: pd.DataFrame) -> pd.Series:
    q0 = calc_data_q_at(frame, 0)
    q4 = calc_data_q_at(frame, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return finite((q0 - q4) / q4.abs())


def calc_ttm_growth_zscore(frame: pd.DataFrame) -> pd.Series:
    ttms = [calc_ttm_at(frame, offset) for offset in range(9)]
    growths = [finite((ttms[i] - ttms[i+1]) / ttms[i+1].abs()) for i in range(8)]
    gframe = pd.concat(growths, axis=1)
    mean = gframe.mean(axis=1, skipna=True)
    std = gframe.std(axis=1, ddof=1, skipna=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        return finite((gframe.iloc[:, 0] - mean) / std)


def calc_ratio_q(np_frame: pd.DataFrame, ta_frame: pd.DataFrame, offset: int) -> pd.Series:
    numerator = calc_data_q_at(np_frame, offset)
    denominator, _ = nth_latest_by_column(ta_frame, offset)
    with np.errstate(divide="ignore", invalid="ignore"):
        return finite(numerator / denominator.where(denominator > 0.0))


def calc_ratio_q_delta(np_frame: pd.DataFrame, ta_frame: pd.DataFrame) -> pd.Series:
    return finite(calc_ratio_q(np_frame, ta_frame, 0) - calc_ratio_q(np_frame, ta_frame, 4))


# ── Build FAST merged frame ──

def build_fast_np_frame(T: pd.Timestamp) -> pd.DataFrame:
    formal = pit_slice(load_matrix(M_NP), T)
    express = pit_slice(load_matrix(M_EXPRESS_NP), T)
    forecast = pit_slice(load_matrix(M_FORECAST_NP), T)
    return concat_fast_frames(formal, express, forecast)


# ── Compute factor for a date ──

def compute_factor(factor_spec: dict, T: pd.Timestamp) -> pd.Series:
    formula = factor_spec["formula"]

    if formula == "fast_growth_q_yoy":
        frame = build_fast_np_frame(T)
        return calc_growth_q_yoy(frame)

    elif formula == "fast_ttm_growth_zscore":
        frame = build_fast_np_frame(T)
        return calc_ttm_growth_zscore(frame)

    elif formula == "ratio_q_delta_np_ta":
        np_frame = pit_slice(load_matrix(M_NP), T)
        ta_frame = pit_slice(load_matrix(M_TA), T)
        return calc_ratio_q_delta(np_frame, ta_frame)

    elif formula == "growth_yoy_or":
        or_frame = pit_slice(load_matrix(M_OR), T)
        return calc_growth_yoy(or_frame)

    elif formula == "growth_q_yoy_or":
        or_frame = pit_slice(load_matrix(M_OR), T)
        return calc_growth_q_yoy(or_frame)

    else:
        raise ValueError(f"Unknown formula: {formula}")


# ── Load legacy CSV ──

def load_legacy(factor_code: str, date_str: str) -> pd.Series:
    path = LEGACY_ROOT / factor_code / "n_raw" / f"{date_str}.csv"
    df = pd.read_csv(path, index_col=0)
    col = df.columns[0] if len(df.columns) == 1 else "n_raw"
    series = pd.to_numeric(df[col], errors="coerce")
    series.index = series.index.astype(str).str.strip()
    return series


# ── Three-level drift decomposition ──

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
    if same_sign.sum() >= 10:
        corr_no_flip = spearmanr(rq_v[same_sign], leg_v[same_sign]).statistic
    else:
        corr_no_flip = np.nan

    rel_diff = ((rq_v - leg_v) / leg_v.abs().clip(lower=1e-6)).abs()
    exact_match = rel_diff < 0.001
    n_changed = int((~exact_match & same_sign).sum())
    if exact_match.sum() >= 10:
        corr_exact = spearmanr(rq_v[exact_match], leg_v[exact_match]).statistic
    else:
        corr_exact = np.nan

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


# ── Main ──

def main():
    results = {}
    for fspec in FACTORS:
        code = fspec["code"]
        print(f"\n{'='*60}")
        print(f"Factor: {code}")
        print(f"Formula: {fspec['formula']}")
        print(f"{'='*60}")

        factor_results = []
        pass_count = 0
        for date_str in DATES:
            T = pd.Timestamp(date_str)
            try:
                rq_vals = compute_factor(fspec, T)
                leg_vals = load_legacy(code, date_str)
                decomp = decompose_drift(rq_vals, leg_vals)
                spear = decomp["spearman_all"]
                passed = spear >= 0.90 if not np.isnan(spear) else False
                if passed:
                    pass_count += 1
                decomp["date"] = date_str
                decomp["pass_090"] = passed
                factor_results.append(decomp)
                flag = "PASS" if passed else "FAIL"
                print(f"  {date_str}: Spearman={spear:.4f} [{flag}]  flip={decomp.get('n_flip','?')}({decomp.get('pct_flip','?')}%)  changed={decomp.get('n_changed','?')}({decomp.get('pct_changed','?')}%)")
                if decomp.get("spearman_no_flip") is not None:
                    print(f"           no_flip={decomp['spearman_no_flip']:.4f}  exact={decomp.get('spearman_exact', '?')}")
            except Exception as e:
                print(f"  {date_str}: ERROR - {e}")
                factor_results.append({"date": date_str, "error": str(e)})

        print(f"\n  Summary: {pass_count}/{len(DATES)} PASS (≥0.90)")
        spearmans = [r["spearman_all"] for r in factor_results if "spearman_all" in r and not np.isnan(r.get("spearman_all", np.nan))]
        if spearmans:
            print(f"  Min={min(spearmans):.4f}  Median={np.median(spearmans):.4f}  Max={max(spearmans):.4f}")
        results[code] = {
            "pass_count": pass_count,
            "total": len(DATES),
            "min_spearman": round(min(spearmans), 6) if spearmans else None,
            "median_spearman": round(float(np.median(spearmans)), 6) if spearmans else None,
            "dates": factor_results,
        }

    out_path = pathlib.Path(__file__).parent / "drift_ablation_batch2_results.json"
    with open(out_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    print(f"\nResults saved to {out_path}")


if __name__ == "__main__":
    main()
