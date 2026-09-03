"""Deep ablation for 3 failing Cat3 factors.

ROA_Q_DELTA / ROE_Q_DELTA (no suffix): test all NP × denominator × formula variants
NP_EX_TTM_ACCL_SLHTZB: test multiple ACCL definitions
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PROJECT_ROOT = Path(__file__).resolve().parents[5]
MATRIX_DIR = PROJECT_ROOT / ".data" / "matrix"
TRANS_ROOT = Path.home() / "Downloads/trans"

SMOKE_DATES = [
    "20150626", "20150629", "20150630", "20150701", "20150702",
    "20180626", "20180627", "20180628", "20180629", "20180702",
    "20200624", "20200629", "20200630", "20200701", "20200702",
    "20250626", "20250627", "20250630", "20250701", "20250702",
]

# All candidate matrices
M_NP_PARENT = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_NP_TOTAL = "ricequant_cn_eq_stock_fin_is_all_net_profit"
M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
M_NP_DEDUCT_NONREC = "ricequant_cn_eq_stock_fin_is_all_net_profit_deduct_non_recurring_pnl"
M_NONREC_PNL = "ricequant_cn_eq_stock_fin_is_all_non_recurring_pnl"
M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
M_EQUITY_TOTAL = "ricequant_cn_eq_stock_fin_bs_all_total_equity"

_cache: dict[str, pd.DataFrame] = {}

def _load(name: str) -> pd.DataFrame:
    if name not in _cache:
        p = MATRIX_DIR / f"{name}.parquet"
        if not p.exists():
            raise FileNotFoundError(p)
        _cache[name] = pd.read_parquet(p)
    return _cache[name]


def _pit(df: pd.DataFrame, T: str) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        return df[df.index.get_level_values("ann_date") <= T]
    return df[df.index <= T]


def _load_data(fields: list[str], date: str) -> dict[str, pd.DataFrame]:
    iso = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    return {f: _pit(_load(f), iso) for f in fields}


def _last_visible_by_biz(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.index, pd.MultiIndex):
        return frame.groupby(level="biz_date").last()
    return frame


def _nth_latest(frame: pd.DataFrame, n: int):
    frame = _last_visible_by_biz(frame)
    valid = frame.notna()
    k = valid.sum(axis=0)
    target = (k - 1 - n).clip(lower=0)
    vals = pd.Series(np.nan, index=frame.columns, dtype="float64")
    dates = pd.Series(pd.NaT, index=frame.columns)
    for ci, col in enumerate(frame.columns):
        t = int(target.iloc[ci])
        vr = frame.index[valid.iloc[:, ci]]
        if len(vr) > t:
            idx = vr[t]
            vals.iloc[ci] = frame.at[idx, col]
            dates.iloc[ci] = idx
    return vals, dates


def _fin(s):
    if isinstance(s, pd.Series):
        return s.where(np.isfinite(s.to_numpy(dtype="float64", na_value=np.nan)))
    return s


def _data_q(data, field, offset):
    frame = _last_visible_by_biz(data[field])
    q0, q0d = _nth_latest(frame, offset)
    q1, _ = _nth_latest(frame, offset + 1)
    rd = pd.to_datetime(q0d)
    mmdd = rd.dt.month * 100 + rd.dt.day
    out = q0.copy()
    not_q1 = mmdd != 331
    out[not_q1] = q0[not_q1] - q1[not_q1]
    return _fin(out)


def _cum(data, field, offset):
    """Cumulative value at offset (not quarterly)."""
    frame = _last_visible_by_biz(data[field])
    v, _ = _nth_latest(frame, offset)
    return _fin(v)


def _avg_den(data, field, offset):
    """Average of offset and offset+1 for denominator."""
    frame = _last_visible_by_biz(data[field])
    v0, _ = _nth_latest(frame, offset)
    v1, _ = _nth_latest(frame, offset + 1)
    return _fin(pd.concat([v0, v1], axis=1).mean(axis=1, skipna=True))


def _ttm(data, field, offset):
    frame = _last_visible_by_biz(data[field])
    q0, q0d = _nth_latest(frame, offset)
    q4, _ = _nth_latest(frame, offset + 4)
    ya, _ = _nth_latest(frame, offset + 3)
    rd = pd.to_datetime(q0d)
    mmdd = rd.dt.month * 100 + rd.dt.day
    is_ann = mmdd == 1231
    ttm = q0 - q4 + ya
    ttm[is_ann] = q0[is_ann]
    return _fin(ttm)


# ── ROA/ROE DELTA variants ──

def ratio_q_delta(data, num_field, den_field, den_mode="point"):
    """Q0 ratio - Q4 ratio. den_mode: point (Q0 den) or avg (avg Q0,Q1 den)."""
    def _ratio(offset):
        nq = _data_q(data, num_field, offset)
        if den_mode == "avg":
            d = _avg_den(data, den_field, offset)
        else:
            frame = _last_visible_by_biz(data[den_field])
            d, _ = _nth_latest(frame, offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            return _fin(nq / d.where(d > 0.0))
    return _fin(_ratio(0) - _ratio(4))


def ratio_cum_delta(data, num_field, den_field, den_mode="point"):
    """Cumulative ratio delta: (CUM_Q0/DEN_Q0) - (CUM_Q4/DEN_Q4)."""
    def _ratio(offset):
        n = _cum(data, num_field, offset)
        if den_mode == "avg":
            d = _avg_den(data, den_field, offset)
        else:
            frame = _last_visible_by_biz(data[den_field])
            d, _ = _nth_latest(frame, offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            return _fin(n / d.where(d > 0.0))
    return _fin(_ratio(0) - _ratio(4))


def ratio_q_yoy(data, num_field, den_field, den_mode="point"):
    """(Q0 ratio - Q4 ratio) / |Q4 ratio|."""
    def _ratio(offset):
        nq = _data_q(data, num_field, offset)
        if den_mode == "avg":
            d = _avg_den(data, den_field, offset)
        else:
            frame = _last_visible_by_biz(data[den_field])
            d, _ = _nth_latest(frame, offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            return _fin(nq / d.where(d > 0.0))
    r0, r4 = _ratio(0), _ratio(4)
    with np.errstate(divide="ignore", invalid="ignore"):
        return _fin((r0 - r4) / r4.abs())


def ratio_ttm_delta(data, num_field, den_field, den_mode="point"):
    """TTM ratio delta: (TTM_Q0/DEN_Q0) - (TTM_Q4/DEN_Q4)."""
    def _ratio(offset):
        n = _ttm(data, num_field, offset)
        if den_mode == "avg":
            d = _avg_den(data, den_field, offset)
        else:
            frame = _last_visible_by_biz(data[den_field])
            d, _ = _nth_latest(frame, offset)
        with np.errstate(divide="ignore", invalid="ignore"):
            return _fin(n / d.where(d > 0.0))
    return _fin(_ratio(0) - _ratio(4))


# ── NP_EX_TTM_ACCL variants ──

def ttm_accl_zscore(data, field, n_periods=4):
    """Z-score of latest TTM growth across n_periods."""
    quarters = [_ttm(data, field, off) for off in range(n_periods - 1, -1, -1)]
    g = []
    for i in range(1, len(quarters)):
        prev, curr = quarters[i - 1], quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_fin((curr - prev) / prev.abs()))
    latest = g[-1]
    frame = pd.concat(g, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest - mean) / std.where(std > 0)
    z[cnt < 3] = np.nan
    return _fin(z)


def ttm_accl_simple(data, field, n_periods=4):
    """Simple acceleration: g(t) - g(t-1) where g = TTM growth."""
    quarters = [_ttm(data, field, off) for off in range(n_periods - 1, -1, -1)]
    g = []
    for i in range(1, len(quarters)):
        prev, curr = quarters[i - 1], quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_fin((curr - prev) / prev.abs()))
    return _fin(g[-1] - g[-2])


def q_accl_zscore(data, field, n_periods=4):
    """Z-score of latest quarterly growth (from cumulative)."""
    quarters = [_data_q(data, field, off) for off in range(n_periods - 1, -1, -1)]
    g = []
    for i in range(1, len(quarters)):
        prev, curr = quarters[i - 1], quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_fin((curr - prev) / prev.abs()))
    latest = g[-1]
    frame = pd.concat(g, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest - mean) / std.where(std > 0)
    z[cnt < 3] = np.nan
    return _fin(z)


def ttm_g_zscore_8period(data, field):
    """8-period TTM growth z-score (wider window)."""
    quarters = [_ttm(data, field, off) for off in range(8 - 1, -1, -1)]
    g = []
    for i in range(1, len(quarters)):
        prev, curr = quarters[i - 1], quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_fin((curr - prev) / prev.abs()))
    latest = g[-1]
    frame = pd.concat(g, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest - mean) / std.where(std > 0)
    z[cnt < 3] = np.nan
    return _fin(z)


def cum_yoy_accl_zscore(data, field, n_periods=4):
    """YoY growth of cumulative (not quarterly), then z-score."""
    quarters = [_cum(data, field, off) for off in range(n_periods + 3, -1, -1)]
    g = []
    for i in range(4, len(quarters)):
        prev4 = quarters[i - 4]
        curr = quarters[i]
        with np.errstate(divide="ignore", invalid="ignore"):
            g.append(_fin((curr - prev4) / prev4.abs()))
    if len(g) < 3:
        return pd.Series(dtype="float64")
    latest = g[-1]
    frame = pd.concat(g, axis=1)
    mean = frame.mean(axis=1, skipna=True)
    std = frame.std(axis=1, skipna=True, ddof=1)
    cnt = frame.notna().sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (latest - mean) / std.where(std > 0)
    z[cnt < 3] = np.nan
    return _fin(z)


def read_legacy(fc: str, date: str) -> pd.Series:
    path = TRANS_ROOT / fc / "n_raw" / f"{date}.csv"
    if not path.exists():
        return pd.Series(dtype="float64")
    df = pd.read_csv(path, header=None, names=["sym", "val"])
    s = pd.to_numeric(df["val"], errors="coerce")
    s.index = df["sym"].astype(str)
    return s


def test_variant(name: str, calc_fn, fields: list[str], fc: str, dates: list[str]) -> dict:
    corrs = []
    for date in dates:
        legacy = read_legacy(fc, date)
        if legacy.empty:
            continue
        data = _load_data(fields, date)
        try:
            aqh = calc_fn(data)
        except Exception as e:
            continue
        if aqh is None or (isinstance(aqh, pd.Series) and aqh.empty):
            continue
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
        sp, _ = spearmanr(l, a)
        corrs.append({"date": date, "pearson": pearson, "spearman": sp, "n": len(l)})
    if not corrs:
        return {"name": name, "n_dates": 0}
    df = pd.DataFrame(corrs)
    return {
        "name": name,
        "n_dates": len(df),
        "spear_min": df["spearman"].min(),
        "spear_med": df["spearman"].median(),
        "spear_pass": (df["spearman"] >= 0.90).sum(),
        "pear_min": df["pearson"].min(),
        "pear_med": df["pearson"].median(),
        "pear_pass": (df["pearson"] >= 0.90).sum(),
    }


def main():
    all_results = []

    # ═══ ROA_Q_DELTA (no suffix) ═══
    print("=" * 70)
    print("  ROA_Q_DELTA — testing all NP × denominator × formula variants")
    print("=" * 70)

    roa_fields_base = [M_TOTAL_ASSETS]
    roa_np_candidates = [
        ("NP_parent", M_NP_PARENT),
        ("NP_total", M_NP_TOTAL),
        ("NP_deduct", M_NP_DEDUCT),
    ]
    roa_formulas = [
        ("ratio_q_delta_point", lambda d, nf: ratio_q_delta(d, nf, M_TOTAL_ASSETS, "point")),
        ("ratio_q_delta_avg", lambda d, nf: ratio_q_delta(d, nf, M_TOTAL_ASSETS, "avg")),
        ("ratio_cum_delta_point", lambda d, nf: ratio_cum_delta(d, nf, M_TOTAL_ASSETS, "point")),
        ("ratio_cum_delta_avg", lambda d, nf: ratio_cum_delta(d, nf, M_TOTAL_ASSETS, "avg")),
        ("ratio_q_yoy_point", lambda d, nf: ratio_q_yoy(d, nf, M_TOTAL_ASSETS, "point")),
        ("ratio_ttm_delta_point", lambda d, nf: ratio_ttm_delta(d, nf, M_TOTAL_ASSETS, "point")),
        ("ratio_ttm_delta_avg", lambda d, nf: ratio_ttm_delta(d, nf, M_TOTAL_ASSETS, "avg")),
    ]

    for np_name, np_field in roa_np_candidates:
        for fm_name, fm_fn in roa_formulas:
            label = f"{np_name}/{fm_name}"
            fields = [np_field, M_TOTAL_ASSETS]
            r = test_variant(label, lambda d, _nf=np_field, _fn=fm_fn: _fn(d, _nf), fields, "ROA_Q_DELTA", SMOKE_DATES)
            r["factor"] = "ROA_Q_DELTA"
            all_results.append(r)
            if r["n_dates"] > 0:
                sp = f"spear min={r['spear_min']:+.4f} med={r['spear_med']:+.4f} pass={r['spear_pass']}/{r['n_dates']}"
                print(f"  {label:45s} {sp}")

    # ═══ ROE_Q_DELTA (no suffix) ═══
    print("\n" + "=" * 70)
    print("  ROE_Q_DELTA — testing all NP × denominator × formula variants")
    print("=" * 70)

    roe_den_candidates = [
        ("equity_parent", M_EQUITY_PARENT),
        ("equity_total", M_EQUITY_TOTAL),
        ("total_assets", M_TOTAL_ASSETS),
    ]
    roe_np_candidates = roa_np_candidates

    roe_formulas = [
        ("ratio_q_delta_point", lambda d, nf, df: ratio_q_delta(d, nf, df, "point")),
        ("ratio_q_delta_avg", lambda d, nf, df: ratio_q_delta(d, nf, df, "avg")),
        ("ratio_cum_delta_point", lambda d, nf, df: ratio_cum_delta(d, nf, df, "point")),
        ("ratio_cum_delta_avg", lambda d, nf, df: ratio_cum_delta(d, nf, df, "avg")),
        ("ratio_q_yoy_point", lambda d, nf, df: ratio_q_yoy(d, nf, df, "point")),
        ("ratio_ttm_delta_point", lambda d, nf, df: ratio_ttm_delta(d, nf, df, "point")),
        ("ratio_ttm_delta_avg", lambda d, nf, df: ratio_ttm_delta(d, nf, df, "avg")),
    ]

    for np_name, np_field in roe_np_candidates:
        for den_name, den_field in roe_den_candidates:
            for fm_name, fm_fn in roe_formulas:
                label = f"{np_name}/{den_name}/{fm_name}"
                fields = [np_field, den_field]
                r = test_variant(
                    label,
                    lambda d, _nf=np_field, _df=den_field, _fn=fm_fn: _fn(d, _nf, _df),
                    fields, "ROE_Q_DELTA", SMOKE_DATES
                )
                r["factor"] = "ROE_Q_DELTA"
                all_results.append(r)
                if r["n_dates"] > 0:
                    sp = f"spear min={r['spear_min']:+.4f} med={r['spear_med']:+.4f} pass={r['spear_pass']}/{r['n_dates']}"
                    print(f"  {label:55s} {sp}")

    # ═══ NP_EX_TTM_ACCL_SLHTZB ═══
    print("\n" + "=" * 70)
    print("  NP_EX_TTM_ACCL_SLHTZB — testing ACCL definition variants")
    print("=" * 70)

    accl_np_candidates = [
        ("NP_deduct", M_NP_DEDUCT),
        ("NP_parent", M_NP_PARENT),
        ("NP_total", M_NP_TOTAL),
        ("NP_deduct_nonrec_field", M_NP_DEDUCT_NONREC),
    ]
    accl_formulas = [
        ("ttm_accl_zscore_4", lambda d, f: ttm_accl_zscore(d, f, 4)),
        ("ttm_accl_zscore_8", lambda d, f: ttm_g_zscore_8period(d, f)),
        ("ttm_accl_simple", lambda d, f: ttm_accl_simple(d, f, 4)),
        ("q_accl_zscore_4", lambda d, f: q_accl_zscore(d, f, 4)),
        ("cum_yoy_accl_zscore", lambda d, f: cum_yoy_accl_zscore(d, f, 4)),
    ]
    # Also test parent-minus-nonrec with different accl definitions
    accl_special = [
        ("parent_minus_nonrec/ttm_zscore_8", M_NP_PARENT, M_NONREC_PNL, "ttm8"),
        ("parent_minus_nonrec/ttm_zscore_4", M_NP_PARENT, M_NONREC_PNL, "ttm4"),
        ("parent_minus_nonrec/q_zscore_4", M_NP_PARENT, M_NONREC_PNL, "q4"),
    ]

    for np_name, np_field in accl_np_candidates:
        fields_needed = [np_field]
        if np_field == M_NP_DEDUCT:
            fields_needed = [M_NP_DEDUCT]
        for fm_name, fm_fn in accl_formulas:
            label = f"{np_name}/{fm_name}"
            r = test_variant(
                label,
                lambda d, _nf=np_field, _fn=fm_fn: _fn(d, _nf),
                fields_needed, "NP_EX_TTM_ACCL_SLHTZB", SMOKE_DATES
            )
            r["factor"] = "NP_EX_TTM_ACCL_SLHTZB"
            all_results.append(r)
            if r["n_dates"] > 0:
                sp = f"spear min={r['spear_min']:+.4f} med={r['spear_med']:+.4f} pass={r['spear_pass']}/{r['n_dates']}"
                print(f"  {label:55s} {sp}")

    # Special: parent_minus_nonrec variants
    def _parent_minus_nonrec_ttm(data, offset):
        t1 = _ttm(data, M_NP_PARENT, offset)
        t2 = _ttm(data, M_NONREC_PNL, offset)
        return _fin(t1 - t2)

    def _parent_minus_nonrec_q(data, offset):
        q1 = _data_q(data, M_NP_PARENT, offset)
        q2 = _data_q(data, M_NONREC_PNL, offset)
        return _fin(q1 - q2)

    def pmn_ttm_zscore(data, n):
        quarters = [_parent_minus_nonrec_ttm(data, off) for off in range(n - 1, -1, -1)]
        g = []
        for i in range(1, len(quarters)):
            prev, curr = quarters[i - 1], quarters[i]
            with np.errstate(divide="ignore", invalid="ignore"):
                g.append(_fin((curr - prev) / prev.abs()))
        latest = g[-1]
        frame = pd.concat(g, axis=1)
        mean = frame.mean(axis=1, skipna=True)
        std = frame.std(axis=1, skipna=True, ddof=1)
        cnt = frame.notna().sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            z = (latest - mean) / std.where(std > 0)
        z[cnt < 3] = np.nan
        return _fin(z)

    def pmn_q_zscore(data, n):
        quarters = [_parent_minus_nonrec_q(data, off) for off in range(n - 1, -1, -1)]
        g = []
        for i in range(1, len(quarters)):
            prev, curr = quarters[i - 1], quarters[i]
            with np.errstate(divide="ignore", invalid="ignore"):
                g.append(_fin((curr - prev) / prev.abs()))
        latest = g[-1]
        frame = pd.concat(g, axis=1)
        mean = frame.mean(axis=1, skipna=True)
        std = frame.std(axis=1, skipna=True, ddof=1)
        cnt = frame.notna().sum(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            z = (latest - mean) / std.where(std > 0)
        z[cnt < 3] = np.nan
        return _fin(z)

    pmn_fields = [M_NP_PARENT, M_NONREC_PNL]
    for label_name, fn, n in [
        ("parent-nonrec/ttm_zscore_4", pmn_ttm_zscore, 4),
        ("parent-nonrec/ttm_zscore_8", pmn_ttm_zscore, 8),
        ("parent-nonrec/q_zscore_4", pmn_q_zscore, 4),
    ]:
        r = test_variant(
            label_name,
            lambda d, _fn=fn, _n=n: _fn(d, _n),
            pmn_fields, "NP_EX_TTM_ACCL_SLHTZB", SMOKE_DATES
        )
        r["factor"] = "NP_EX_TTM_ACCL_SLHTZB"
        all_results.append(r)
        if r["n_dates"] > 0:
            sp = f"spear min={r['spear_min']:+.4f} med={r['spear_med']:+.4f} pass={r['spear_pass']}/{r['n_dates']}"
            print(f"  {label_name:55s} {sp}")

    # ═══ Summary: top variants ═══
    print("\n\n" + "=" * 80)
    print("  TOP VARIANTS BY SPEARMAN MIN (per factor)")
    print("=" * 80)
    df = pd.DataFrame([r for r in all_results if r.get("n_dates", 0) > 0])
    for fc in ["ROA_Q_DELTA", "ROE_Q_DELTA", "NP_EX_TTM_ACCL_SLHTZB"]:
        sub = df[df["factor"] == fc].sort_values("spear_min", ascending=False).head(5)
        print(f"\n  {fc}:")
        for _, row in sub.iterrows():
            p = f"spear min={row['spear_min']:+.4f} med={row['spear_med']:+.4f} pass={int(row['spear_pass'])}/{int(row['n_dates'])}"
            print(f"    {row['name']:55s} {p}")

    out = Path(__file__).parent / "ablation_cat3_deep_results.csv"
    df.to_csv(out, index=False)
    print(f"\n  Saved to {out}")


if __name__ == "__main__":
    main()
