"""
Ablation for EBEV_SLHTZB and EBITEV_SLHTZB.

EBEV = EBITDA / EV  (no cash)
EBITEV = EBIT / EV  (no cash)

Where:
  EBIT = total_profit_TTM + financial_expense_TTM
  EBITDA = EBIT + TTM(fixed_asset_depreciation) + TTM(intangible_asset_amortization) + TTM(deferred_expense_amortization)
  EV = close * total_shares + short_term_loans + borrowings_from_central_banks + non_current_liability_due_one_year + long_term_loans + bond_payable + minority_interest

factor.py has ebit[total_profit <= 0] = nan in _calc_ebitda — we test both with and without this filter.
"""
import sys, json, pathlib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

LEGACY_ROOT = pathlib.Path.home() / "Downloads" / "trans"
MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")

M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
M_SHARES = "ricequant_cn_eq_stock_shares_1d_total"
M_TP_TTM = "ricequant_cn_eq_stock_fin_is_all_total_profitTTM"
M_FE_TTM = "ricequant_cn_eq_stock_fin_is_all_financial_expenseTTM"
M_DEP = "ricequant_cn_eq_stock_fin_cf_all_fixed_asset_depreciation"
M_AMORT_IA = "ricequant_cn_eq_stock_fin_cf_all_intangible_asset_amortization"
M_AMORT_DE = "ricequant_cn_eq_stock_fin_cf_all_deferred_expense_amortization"
BS_FIELDS = [
    "ricequant_cn_eq_stock_fin_bs_all_short_term_loans",
    "ricequant_cn_eq_stock_fin_bs_all_borrowings_from_central_banks",
    "ricequant_cn_eq_stock_fin_bs_all_non_current_liability_due_one_year",
    "ricequant_cn_eq_stock_fin_bs_all_long_term_loans",
    "ricequant_cn_eq_stock_fin_bs_all_bond_payable",
    "ricequant_cn_eq_stock_fin_bs_all_minority_interest",
]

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


def pit_latest_row(matrix: pd.DataFrame, T: pd.Timestamp) -> pd.Series:
    sliced = pit_slice(matrix, T)
    if sliced.empty:
        return pd.Series(dtype="float64")
    return pd.to_numeric(sliced.iloc[-1], errors="coerce")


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


def calc_ttm_from_cumulative(pit_frame: pd.DataFrame) -> pd.Series:
    biz_frame = last_visible_by_biz(pit_frame)
    vals = []
    dates_list = []
    for idx in range(7):
        value, report_date = nth_latest_by_column(biz_frame, idx)
        vals.append(value)
        dates_list.append(report_date)
    q0 = vals[0].fillna(0.0)
    q1, q2, q3, q4, q5, q6 = vals[1:]
    missing = [v.isna() for v in vals]
    mmdd = dates_list[0].dt.month * 100 + dates_list[0].dt.day
    out = pd.Series(np.nan, index=biz_frame.columns, dtype="float64")

    is_q1 = mmdd == 331
    q4f, q1f = q4.copy(), q1.copy()
    flag = is_q1 & missing[4]; q4f[flag] = q3[flag] / 2.0
    flag = is_q1 & missing[4] & missing[3]; q4f[flag] = q2[flag] / 3.0
    flag = is_q1 & missing[4] & missing[3] & missing[2]; q4f[flag] = q1[flag] / 4.0
    flag = is_q1 & missing[1]; q1f[flag] = q2[flag] / 3.0 * 4.0
    flag = is_q1 & missing[1] & missing[2]; q1f[flag] = q3[flag] * 2.0
    flag = is_q1 & missing[1] & missing[2] & missing[3]; q1f[flag] = q4[flag] * 4.0
    flag = is_q1 & missing[1] & missing[2] & missing[3] & missing[4]
    q1f[flag] = q0[flag] * 4.0; q4f[flag] = q0[flag]
    out[is_q1] = q0[is_q1] + q1f[is_q1] - q4f[is_q1]

    is_q2 = mmdd == 630
    q4f, q2f = q4.copy(), q2.copy()
    flag = is_q2 & missing[4]; q4f[flag] = q3[flag] / 3.0 * 2.0
    flag = is_q2 & missing[4] & missing[3]; q4f[flag] = q5[flag] * 2.0
    flag = is_q2 & missing[4] & missing[3] & missing[5]; q4f[flag] = q2[flag] / 2.0
    flag = is_q2 & missing[2]; q2f[flag] = q3[flag] / 3.0 * 4.0
    flag = is_q2 & missing[2] & missing[3]; q2f[flag] = q4[flag] * 2.0
    flag = is_q2 & missing[2] & missing[3] & missing[4]; q2f[flag] = q5[flag] * 4.0
    flag = is_q2 & missing[2] & missing[3] & missing[4] & missing[5]
    q2f[flag] = q0[flag] * 2.0; q4f[flag] = q0[flag]
    out[is_q2] = q0[is_q2] + q2f[is_q2] - q4f[is_q2]

    is_q3 = mmdd == 930
    q4f, q3f = q4.copy(), q3.copy()
    flag = is_q3 & missing[4]; q4f[flag] = q3[flag] / 4.0 * 3.0
    flag = is_q3 & missing[4] & missing[3]; q4f[flag] = q5[flag] / 2.0 * 3.0
    flag = is_q3 & missing[4] & missing[3] & missing[5]; q4f[flag] = q6[flag] * 3.0
    flag = is_q3 & missing[3]; q3f[flag] = q4[flag] / 3.0 * 4.0
    flag = is_q3 & missing[3] & missing[4]; q3f[flag] = q5[flag] * 2.0
    flag = is_q3 & missing[3] & missing[4] & missing[5]; q3f[flag] = q6[flag] * 4.0
    flag = is_q3 & missing[3] & missing[4] & missing[5] & missing[6]
    q3f[flag] = q0[flag] / 3.0 * 4.0; q4f[flag] = q0[flag]
    out[is_q3] = q0[is_q3] + q3f[is_q3] - q4f[is_q3]

    is_q4 = mmdd == 1231
    out[is_q4] = q0[is_q4]
    return finite(out)


def compute_ev(T: pd.Timestamp) -> pd.Series:
    close_t = pit_latest_row(load_matrix(M_CLOSE), T)
    shares_t = pit_latest_row(load_matrix(M_SHARES), T)
    ev = finite(close_t * shares_t)
    for bs_name in BS_FIELDS:
        bs_pit = pit_slice(load_matrix(bs_name), T)
        latest, _ = nth_latest_by_column(bs_pit, 0)
        ev = ev.add(latest.reindex(ev.index).fillna(0.0), fill_value=0.0)
    return finite(ev)


def compute_ebit(T: pd.Timestamp) -> pd.Series:
    tp_pit = pit_slice(load_matrix(M_TP_TTM), T)
    fe_pit = pit_slice(load_matrix(M_FE_TTM), T)
    tp_biz = last_visible_by_biz(tp_pit)
    fe_biz = last_visible_by_biz(fe_pit)
    if tp_biz.empty:
        return pd.Series(dtype="float64")
    total_profit = tp_biz.iloc[-1]
    fin_exp = fe_biz.iloc[-1] if not fe_biz.empty else pd.Series(0.0, index=total_profit.index)
    return finite(total_profit + fin_exp.fillna(0.0)), total_profit


def compute_ebitda(T: pd.Timestamp):
    ebit, total_profit = compute_ebit(T)
    dep_pit = pit_slice(load_matrix(M_DEP), T)
    amort_ia_pit = pit_slice(load_matrix(M_AMORT_IA), T)
    amort_de_pit = pit_slice(load_matrix(M_AMORT_DE), T)
    dep_ttm = calc_ttm_from_cumulative(dep_pit)
    amort_ia_ttm = calc_ttm_from_cumulative(amort_ia_pit)
    amort_de_ttm = calc_ttm_from_cumulative(amort_de_pit)

    # With factor.py filter: ebit[total_profit <= 0] = nan
    ebit_filtered = ebit.copy()
    ebit_filtered[total_profit <= 0.0] = np.nan
    ebitda_filtered = finite(
        ebit_filtered
        + dep_ttm.reindex(ebit.index).fillna(0.0)
        + amort_ia_ttm.reindex(ebit.index).fillna(0.0)
        + amort_de_ttm.reindex(ebit.index).fillna(0.0)
    )
    ebitda_filtered[ebitda_filtered == 0.0] = np.nan

    # Without filter
    ebitda_no_filter = finite(
        ebit
        + dep_ttm.reindex(ebit.index).fillna(0.0)
        + amort_ia_ttm.reindex(ebit.index).fillna(0.0)
        + amort_de_ttm.reindex(ebit.index).fillna(0.0)
    )
    ebitda_no_filter[ebitda_no_filter == 0.0] = np.nan

    return ebit, ebitda_filtered, ebitda_no_filter


def load_legacy(code: str, dt: str) -> pd.Series:
    path = LEGACY_ROOT / code / "n_raw" / f"{dt}.csv"
    df = pd.read_csv(path, index_col=0)
    col = df.columns[0] if len(df.columns) == 1 else "n_raw"
    s = pd.to_numeric(df[col], errors="coerce")
    s.index = s.index.astype(str).str.strip()
    return s


def decompose(rq: pd.Series, leg: pd.Series) -> dict:
    rq = rq.copy(); leg = leg.copy()
    rq.index = rq.index.astype(str).str.strip()
    leg.index = leg.index.astype(str).str.strip()
    common = rq.dropna().index.intersection(leg.dropna().index)
    r = rq.reindex(common).astype("float64")
    l = leg.reindex(common).astype("float64")
    both = r.notna() & l.notna()
    r, l = r[both], l[both]
    n = len(r)
    if n < 10:
        return {"n": n, "spearman": np.nan}
    corr = spearmanr(r, l).statistic
    sign_match = np.sign(r) == np.sign(l)
    n_flip = int((~sign_match).sum())
    rel_diff = ((r - l) / l.abs().clip(lower=1e-10)).abs()
    exact = int((rel_diff < 0.01).sum())
    corr_no_flip = spearmanr(r[sign_match], l[sign_match]).statistic if sign_match.sum() >= 10 else np.nan
    corr_exact = spearmanr(r[rel_diff < 0.01], l[rel_diff < 0.01]).statistic if exact >= 10 else np.nan
    return {
        "n": n, "spearman": round(corr, 6),
        "n_flip": n_flip, "pct_flip": round(n_flip/n*100, 2),
        "n_changed": int((~(rel_diff < 0.01) & sign_match).sum()),
        "exact_match": exact, "pct_exact": round(exact/n*100, 2),
        "spearman_no_flip": round(corr_no_flip, 6) if not np.isnan(corr_no_flip) else None,
        "spearman_exact": round(corr_exact, 6) if not np.isnan(corr_exact) else None,
    }


def main():
    print("EBEV / EBITEV Ablation — EBITDA/EV and EBIT/EV")
    print("=" * 70)

    all_results = {"EBEV": [], "EBITEV": [], "EBEV_no_filter": [], "EBITDA": [], "EBIT": [], "EV": []}
    pass_counts = {k: 0 for k in all_results}

    for date_str in DATES:
        T = pd.Timestamp(date_str)
        print(f"\n--- {date_str} ---", flush=True)
        try:
            ev = compute_ev(T)
            ebit, ebitda_filtered, ebitda_no_filter = compute_ebitda(T)

            with np.errstate(divide="ignore", invalid="ignore"):
                ebev = finite(ebitda_filtered / ev)
                ebev_nf = finite(ebitda_no_filter / ev)
                ebitev = finite(ebit / ev)

            ebev_leg = load_legacy("EBEV_SLHTZB", date_str)
            ebitev_leg = load_legacy("EBITEV_SLHTZB", date_str)
            ebitda_leg = load_legacy("EBITDA_SLHTZB", date_str)
            ebit_leg = load_legacy("EBIT_SLHTZB", date_str)
            ev_leg = load_legacy("EV_SLHTZB", date_str)

            for name, rq_vals, leg_vals in [
                ("EBEV", ebev, ebev_leg),
                ("EBITEV", ebitev, ebitev_leg),
                ("EBEV_no_filter", ebev_nf, ebev_leg),
                ("EBITDA", ebitda_filtered, ebitda_leg),
                ("EBIT", ebit, ebit_leg),
                ("EV", ev, ev_leg),
            ]:
                d = decompose(rq_vals, leg_vals)
                d["date"] = date_str
                sp = d.get("spearman", np.nan)
                passed = sp >= 0.90 if not np.isnan(sp) else False
                d["pass_090"] = passed
                if passed:
                    pass_counts[name] += 1
                all_results[name].append(d)
                flag = "PASS" if passed else "FAIL"
                extra = f"flip={d.get('n_flip','?')}({d.get('pct_flip','?')}%)" if 'n_flip' in d else ""
                exact_info = f"exact={d.get('spearman_exact','?')}" if d.get('spearman_exact') is not None else ""
                print(f"  {name:18s}: Spearman={sp:.4f} [{flag}]  n={d['n']}  {extra}  {exact_info}", flush=True)

        except Exception as e:
            import traceback
            print(f"  ERROR: {e}", flush=True)
            traceback.print_exc()
            for name in all_results:
                all_results[name].append({"date": date_str, "error": str(e)})

    print("\n" + "=" * 70)
    print("SUMMARY")
    for name in all_results:
        spearmans = [r["spearman"] for r in all_results[name] if "spearman" in r and not np.isnan(r.get("spearman", np.nan))]
        if spearmans:
            print(f"  {name:18s}: {pass_counts[name]}/20 PASS  min={min(spearmans):.4f}  median={np.median(spearmans):.4f}  max={max(spearmans):.4f}")

    out_path = pathlib.Path(__file__).parent / "drift_ablation_ev_group_results.json"
    with open(out_path, "w") as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f"\nResults saved to {out_path}")


if __name__ == "__main__":
    main()
