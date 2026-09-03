"""Ablation: 6 FAST factors × multiple source candidates.

Tests each FAST factor with different notice/express data source
combinations (RQ forecast_earning_floor vs forecast_np_floor,
Wind notice/express as validation) to find which passes ≥0.90
Spearman across all 20 legacy dates.

WHF source code summary:
  EP_Q_FAST:        Data_Q(NoticeNPMin, NP) / TVALUE
  ROA_Q_FAST:       Data_Q(NoticeNPMin, NP) / nanmean(TOT_ASSETS Q0, Q1)
  ROA_Q_DELTA_FAST: Growth_Ratio_Q_DELTA(NoticeNPMin, BS, NP, TOT_ASSETS)
  ROA_Q_G_YOY_FAST: Growth_Ratio_Q_YOY(NoticeNPMin, BS, NP, TOT_ASSETS)
  SALE_G_YOY_FAST:  Growth_YOY(ExpressOR, OPER_REV)
  SALE_Q_G_YOY_FAST: Growth_Q_YOY(ExpressOR, OPER_REV)

NoticeNPMin = merge(AShareProfitNotice, AShareProfitNoticeAdjusted)
  → cumulative 归母净利, 预告+修正合并, adjusted优先
ExpressOR = merge(AShareProfitExpress, AShareProfitExpressAdjusted)
  → cumulative 营业收入, 快报+修正合并, adjusted优先

get_data merge: default=adjusted, fallback to original when:
  - REPORT_PERIOD mismatch
  - adjusted NaN
  - original ann_date > adjusted ann_date
  - (Notice/Express) original STATEMENT_TYPE > adjusted AND same ann_date
"""
import sys, pathlib, warnings
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

MATRIX_DIR = pathlib.Path("/Users/panyue/Projects/AlchemistQuantHub/.data/matrix")
LEGACY_BASE = pathlib.Path.home() / "Downloads/trans"

# ── matrix names ─────────────────────────────────────────────────
# RQ formal financial (cumulative, MultiIndex ann_date/biz_date)
M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
M_OPER_REV_Q  = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
M_TOT_ASSETS  = "ricequant_cn_eq_stock_fin_bs_all_total_assets"
M_EQUITY      = "ricequant_cn_eq_stock_fin_bs_all_total_equity_parent"
M_TVALUE      = "ricequant_cn_eq_stock_valuation_1d_market_cap"

# RQ forecast (预告) — cumulative event PIT
M_RQ_FORECAST_NP_FLOOR    = "ricequant_cn_eq_stock_forecast_event_forecast_np_floor"
M_RQ_FORECAST_EARN_FLOOR  = "ricequant_cn_eq_stock_forecast_event_forecast_earning_floor"

# RQ express (快报) — cumulative event PIT
M_RQ_EXPRESS_NP  = "ricequant_cn_eq_stock_performance_event_np_parent_owners"
M_RQ_EXPRESS_OR  = "ricequant_cn_eq_stock_performance_event_operating_revenue"

# Wind individual source PIT (raw_direct)
M_WIND_NOTICE_NP   = "wind_cn_eq_stock_profitnotice_pit_netprofitmin"
M_WIND_NOTICE_NPF  = "wind_cn_eq_stock_profitnotice_pit_net_parent_firm"
M_WIND_EXPRESS_NP   = "wind_cn_eq_stock_profitexpress_pit_net_profit"
M_WIND_EXPRESS_OR   = "wind_cn_eq_stock_profitexpress_pit_oper_rev"
M_WIND_FORMAL_NP    = "wind_cn_eq_stock_fininfo_is_pit_net_profit"
M_WIND_FORMAL_OR    = "wind_cn_eq_stock_fininfo_is_pit_oper_rev"

# Wind WHF-style combined PIT (factor type, multi-source merge by statement_type priority)
# Original-only versions (408001000 formal)
M_WHF_NOTICE_NP = "wind_cn_eq_stock_finnoticeexpress_pit_net_profit"
M_WHF_EXPRESS_NP = "wind_cn_eq_stock_finexpress_pit_net_profit"
M_WHF_EXPRESS_OR = "wind_cn_eq_stock_finexpress_pit_oper_rev"
# OA merged versions (get_data() Original+Adjusted formal)
M_WHF_NOTICE_NP_OA = "wind_cn_eq_stock_finnoticeexpress_oa_pit_net_profit"
M_WHF_EXPRESS_NP_OA = "wind_cn_eq_stock_finexpress_oa_pit_net_profit"
M_WHF_EXPRESS_OR_OA = "wind_cn_eq_stock_finexpress_oa_pit_oper_rev"
# OA formal only (get_data merged, no notice/express layer)
M_WIND_FORMAL_NP_OA = "wind_cn_eq_stock_fininfo_is_oa_pit_net_profit"
M_WIND_FORMAL_OR_OA = "wind_cn_eq_stock_fininfo_is_oa_pit_oper_rev"

# Gild
M_GILD_FORECAST_NP = "gild_cn_eq_stock_forecast_object10_eprofitfloor"
M_GILD_EXPRESS_NP  = "gild_cn_eq_stock_express_event_npparentcompanyowners"
M_GILD_EXPRESS_OR  = "gild_cn_eq_stock_express_event_operatingrevenue"

# ── load matrix ──────────────────────────────────────────────────
def load_matrix(name):
    path = MATRIX_DIR / f"{name}.parquet"
    if not path.exists():
        print(f"  SKIP matrix not found: {name}")
        return pd.DataFrame()
    df = pd.read_parquet(path)
    df.index = pd.MultiIndex.from_arrays(
        [pd.to_datetime(df.index.get_level_values(0)),
         pd.to_datetime(df.index.get_level_values(1))],
        names=["ann_date", "biz_date"],
    )
    df = df.apply(pd.to_numeric, errors="coerce").astype("float64")
    return df


print("Loading matrices...", flush=True)
matrices = {}
ALL_NAMES = [
    M_NP_PARENT_Q, M_OPER_REV_Q, M_TOT_ASSETS, M_EQUITY, M_TVALUE,
    M_RQ_FORECAST_NP_FLOOR, M_RQ_FORECAST_EARN_FLOOR,
    M_RQ_EXPRESS_NP, M_RQ_EXPRESS_OR,
    M_WIND_NOTICE_NP, M_WIND_NOTICE_NPF, M_WIND_EXPRESS_NP, M_WIND_EXPRESS_OR,
    M_WIND_FORMAL_NP, M_WIND_FORMAL_OR,
    M_WHF_NOTICE_NP, M_WHF_EXPRESS_NP, M_WHF_EXPRESS_OR,
    M_WHF_NOTICE_NP_OA, M_WHF_EXPRESS_NP_OA, M_WHF_EXPRESS_OR_OA,
    M_WIND_FORMAL_NP_OA, M_WIND_FORMAL_OR_OA,
    M_GILD_FORECAST_NP, M_GILD_EXPRESS_NP, M_GILD_EXPRESS_OR,
]
for name in ALL_NAMES:
    matrices[name] = load_matrix(name)
    if not matrices[name].empty:
        print(f"  {name}: {matrices[name].shape}", flush=True)

# New PIT matrices are already in 元 (notice ×10000 done at build time)

# ── PIT helpers ──────────────────────────────────────────────────
_pit_cache: dict[tuple[str, str], pd.DataFrame] = {}

def pit_slice(df, T, *, cache_key: str | None = None):
    """PIT: ann_date <= T, groupby biz_date keep last.  Cached by (cache_key, T)."""
    if cache_key:
        key = (cache_key, str(T))
        if key in _pit_cache:
            return _pit_cache[key]
    if df.empty:
        return pd.DataFrame()
    visible = df.loc[df.index.get_level_values("ann_date") <= T]
    if visible.empty:
        result = pd.DataFrame()
    else:
        result = visible.groupby("biz_date").last().sort_index()
    if cache_key:
        _pit_cache[(cache_key, str(T))] = result
    return result


def nth_latest(pit_frame, n=0):
    """Get nth latest (0=most recent) row from PIT frame."""
    idx = len(pit_frame) - 1 - n
    if idx < 0:
        return pd.Series(np.nan, index=pit_frame.columns, dtype="float64"), None
    return pit_frame.iloc[idx], pit_frame.index[idx]


def get_data_at(pit_frame, n=0):
    """Cumulative value at nth latest report period."""
    val, biz = nth_latest(pit_frame, n)
    return val, biz


def get_q_data_at(pit_frame, n=0):
    """Single-quarter value at nth latest report period.
    MRQ = cum(Q0) - cum(Q1) if not Q1 report, else cum(Q0).
    """
    val0, biz0 = get_data_at(pit_frame, n)
    val1, biz1 = get_data_at(pit_frame, n + 1)
    if biz0 is None:
        return val0
    is_q1 = (biz0.month == 3 and biz0.day == 31)
    if is_q1:
        return val0
    return val0 - val1.fillna(0.0)


# ── FAST merge logic ────────────────────────────────────────────
def pit_fast_slice(T, source_fields):
    """PIT slice each matrix (cached), filter biz_date <= T, combine_first.

    source_fields: list of (matrix_name, matrix_df) ordered by priority.
    First frame wins; subsequent fill NaN only.
    All frames filtered to biz_date <= T to prevent far-future displacement.
    """
    sliced = []
    for name, df in source_fields:
        s = pit_slice(df, T, cache_key=name)
        if not s.empty:
            s = s.loc[s.index <= T]
            if not s.empty:
                sliced.append(s)
    if not sliced:
        return pd.DataFrame()
    result = sliced[0]
    for s in sliced[1:]:
        result = result.combine_first(s)
    return result.sort_index()


# ── factor formulas ──────────────────────────────────────────────
def calc_ep_q_fast(notice_pit, tvalue_series):
    """Data_Q(NoticeNPMin, NP, Q=0) / TVALUE"""
    mrq = get_q_data_at(notice_pit, 0)
    common = mrq.index.intersection(tvalue_series.index)
    mrq_c = mrq.reindex(common)
    tv_c = tvalue_series.reindex(common)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = mrq_c / tv_c
    return out.where(np.isfinite(out))


def calc_roa_q_fast(notice_pit, assets_pit):
    """Data_Q(NoticeNPMin, NP, Q=0) / nanmean(TOT_ASSETS Q0, Q1)"""
    mrq = get_q_data_at(notice_pit, 0)
    a0, _ = get_data_at(assets_pit, 0)
    a1, _ = get_data_at(assets_pit, 1)
    denom = pd.concat([a0, a1], axis=1).mean(axis=1, skipna=True)
    common = mrq.index.intersection(denom.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = mrq.reindex(common) / denom.reindex(common)
    return out.where(np.isfinite(out))


def calc_roa_q_delta_fast(notice_pit, assets_pit):
    """MRQ_NP(Q0)/Assets(Q0) - MRQ_NP(Q4)/Assets(Q4)"""
    mrq0 = get_q_data_at(notice_pit, 0)
    mrq4 = get_q_data_at(notice_pit, 4)
    a0, _ = get_data_at(assets_pit, 0)
    a4, _ = get_data_at(assets_pit, 4)
    idx = mrq0.index.intersection(mrq4.index).intersection(a0.index).intersection(a4.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        r0 = mrq0.reindex(idx) / a0.reindex(idx)
        r4 = mrq4.reindex(idx) / a4.reindex(idx)
        out = r0 - r4
    return out.where(np.isfinite(out))


def calc_roa_q_g_yoy_fast(notice_pit, assets_pit):
    """(MRQ_NP(Q0)/Assets(Q0) - MRQ_NP(Q4)/Assets(Q4)) / |MRQ_NP(Q4)/Assets(Q4)|"""
    mrq0 = get_q_data_at(notice_pit, 0)
    mrq4 = get_q_data_at(notice_pit, 4)
    a0, _ = get_data_at(assets_pit, 0)
    a4, _ = get_data_at(assets_pit, 4)
    idx = mrq0.index.intersection(mrq4.index).intersection(a0.index).intersection(a4.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        r0 = mrq0.reindex(idx) / a0.reindex(idx)
        r4 = mrq4.reindex(idx) / a4.reindex(idx)
        out = (r0 - r4) / r4.abs()
    return out.where(np.isfinite(out))


def calc_sale_g_yoy_fast(or_pit):
    """Growth_YOY(ExpressOR, OPER_REV, Q=0) = (cum0 - cum4) / |cum4|"""
    cum0, _ = get_data_at(or_pit, 0)
    cum4, _ = get_data_at(or_pit, 4)
    idx = cum0.index.intersection(cum4.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (cum0.reindex(idx) - cum4.reindex(idx)) / cum4.reindex(idx).abs()
    return out.where(np.isfinite(out))


def calc_sale_q_g_yoy_fast(or_pit):
    """Growth_Q_YOY(ExpressOR, OPER_REV, Q=0) = (mrq0 - mrq4) / |mrq4|"""
    mrq0 = get_q_data_at(or_pit, 0)
    mrq4 = get_q_data_at(or_pit, 4)
    idx = mrq0.index.intersection(mrq4.index)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (mrq0.reindex(idx) - mrq4.reindex(idx)) / mrq4.reindex(idx).abs()
    return out.where(np.isfinite(out))


# ── source candidates ────────────────────────────────────────────
# For NoticeNPMin factors: different notice NP sources
NOTICE_NP_SOURCES = {
    # ── RQ baselines ──
    "rq_formal_only": (M_NP_PARENT_Q,),
    "rq_formal+forecast_np": (M_NP_PARENT_Q, M_RQ_FORECAST_NP_FLOOR),
    # ── Wind Original-only (408001000) ──
    "wind_orig_notice_np": (M_WHF_NOTICE_NP,),
    "wind_orig_formal_only": (M_WIND_FORMAL_NP,),
    # ── Wind OA merged (get_data() Original+Adjusted) ──
    "wind_oa_formal_only": (M_WIND_FORMAL_NP_OA,),
    "wind_oa_notice_np": (M_WHF_NOTICE_NP_OA,),
    # ── Gild-based ──
    "gild_forecast>formal": (M_GILD_FORECAST_NP, M_NP_PARENT_Q),
}

# For ExpressOR factors: different express OR sources
EXPRESS_OR_SOURCES = {
    "rq_formal+express": (M_OPER_REV_Q, M_RQ_EXPRESS_OR),
    # ── Wind Original-only (408001000) ──
    "wind_orig_express_or": (M_WHF_EXPRESS_OR,),
    # ── Wind OA merged (get_data() Original+Adjusted) ──
    "wind_oa_formal_only": (M_WIND_FORMAL_OR_OA,),
    "wind_oa_express_or": (M_WHF_EXPRESS_OR_OA,),
    # ── Gild-based ──
    "gild_formal+express": (M_OPER_REV_Q, M_GILD_EXPRESS_OR),
}

# ── factor definitions ───────────────────────────────────────────
FACTORS = [
    {
        "code": "EP_Q_FAST_SLHTZB",
        "legacy_dir": "EP_Q_FAST_SLHTZB/n_raw",
        "source_type": "notice_np",
        "calc": "ep_q_fast",
        "needs_tvalue": True,
        "needs_assets": False,
    },
    {
        "code": "ROA_Q_FAST_SLHTZB",
        "legacy_dir": "ROA_Q_FAST_SLHTZB/n_raw",
        "source_type": "notice_np",
        "calc": "roa_q_fast",
        "needs_tvalue": False,
        "needs_assets": True,
    },
    {
        "code": "ROA_Q_DELTA_FAST_SLHTZB",
        "legacy_dir": "ROA_Q_DELTA_FAST_SLHTZB/n_raw",
        "source_type": "notice_np",
        "calc": "roa_q_delta_fast",
        "needs_tvalue": False,
        "needs_assets": True,
    },
    {
        "code": "ROA_Q_G_YOY_FAST_SLHTZB",
        "legacy_dir": "ROA_Q_G_YOY_FAST_SLHTZB/n_raw",
        "source_type": "notice_np",
        "calc": "roa_q_g_yoy_fast",
        "needs_tvalue": False,
        "needs_assets": True,
    },
    {
        "code": "SALE_G_YOY_FAST_SLHTZB",
        "legacy_dir": "SALE_G_YOY_FAST_SLHTZB/n_raw",
        "source_type": "express_or",
        "calc": "sale_g_yoy_fast",
        "needs_tvalue": False,
        "needs_assets": False,
    },
    {
        "code": "SALE_Q_G_YOY_FAST_SLHTZB",
        "legacy_dir": "SALE_Q_G_YOY_FAST_SLHTZB/n_raw",
        "source_type": "express_or",
        "calc": "sale_q_g_yoy_fast",
        "needs_tvalue": False,
        "needs_assets": False,
    },
]

CALC_FNS = {
    "ep_q_fast": calc_ep_q_fast,
    "roa_q_fast": calc_roa_q_fast,
    "roa_q_delta_fast": calc_roa_q_delta_fast,
    "roa_q_g_yoy_fast": calc_roa_q_g_yoy_fast,
    "sale_g_yoy_fast": calc_sale_g_yoy_fast,
    "sale_q_g_yoy_fast": calc_sale_q_g_yoy_fast,
}


# ── main ablation ────────────────────────────────────────────────
def smoke_one_date(factor_values, legacy_dir, dt):
    """Compare factor values to legacy output for one date."""
    leg_path = LEGACY_BASE / legacy_dir / f"{dt}.csv"
    if not leg_path.exists():
        return np.nan, 0
    leg = pd.read_csv(leg_path, header=None, names=["sym", "val"])
    legacy = pd.to_numeric(leg["val"], errors="coerce")
    legacy.index = leg["sym"].astype(str)
    common = factor_values.index.intersection(legacy.index)
    a = factor_values.reindex(common)
    l = legacy.reindex(common)
    both = a.notna() & l.notna()
    if both.sum() < 10:
        return np.nan, int(both.sum())
    sp = stats.spearmanr(a[both], l[both]).statistic
    return sp, int(both.sum())


def run_ablation():
    # Get smoke dates from first available legacy dir
    for f in FACTORS:
        leg_dir = LEGACY_BASE / f["legacy_dir"]
        if leg_dir.exists():
            SMOKE_DATES = sorted(p.stem for p in leg_dir.glob("*.csv"))
            break
    else:
        print("ERROR: no legacy data found")
        return

    print(f"\nSmoke dates: {len(SMOKE_DATES)} dates ({SMOKE_DATES[0]} .. {SMOKE_DATES[-1]})")

    # Pre-compute PIT slices for all shared matrices at all dates
    import time as _time
    print("\nPre-computing PIT slices for shared matrices...", flush=True)
    shared_matrices = [
        M_NP_PARENT_Q, M_OPER_REV_Q, M_TOT_ASSETS, M_TVALUE,
        M_RQ_FORECAST_NP_FLOOR, M_RQ_FORECAST_EARN_FLOOR,
        M_RQ_EXPRESS_NP, M_RQ_EXPRESS_OR,
        M_WIND_NOTICE_NP, M_WIND_EXPRESS_NP, M_WIND_EXPRESS_OR,
        M_WIND_FORMAL_NP, M_WIND_FORMAL_OR,
        M_WHF_NOTICE_NP, M_WHF_EXPRESS_NP, M_WHF_EXPRESS_OR,
        M_WHF_NOTICE_NP_OA, M_WHF_EXPRESS_NP_OA, M_WHF_EXPRESS_OR_OA,
        M_WIND_FORMAL_NP_OA, M_WIND_FORMAL_OR_OA,
        M_GILD_FORECAST_NP, M_GILD_EXPRESS_NP, M_GILD_EXPRESS_OR,
    ]
    for mname in shared_matrices:
        if matrices[mname].empty:
            continue
        t0 = _time.time()
        for dt in SMOKE_DATES:
            pit_slice(matrices[mname], pd.Timestamp(dt), cache_key=mname)
        print(f"  {mname}: {len(SMOKE_DATES)} dates in {_time.time()-t0:.1f}s", flush=True)

    for factor_def in FACTORS:
        code = factor_def["code"]
        legacy_dir = factor_def["legacy_dir"]
        source_type = factor_def["source_type"]
        calc_name = factor_def["calc"]

        # Check legacy exists
        if not (LEGACY_BASE / legacy_dir).exists():
            print(f"\n{'='*70}")
            print(f"  {code} — SKIP (legacy dir not found: {legacy_dir})")
            continue

        # Get per-factor smoke dates
        factor_dates = sorted(p.stem for p in (LEGACY_BASE / legacy_dir).glob("*.csv"))
        if not factor_dates:
            print(f"\n{'='*70}")
            print(f"  {code} — SKIP (no legacy dates)")
            continue

        sources = NOTICE_NP_SOURCES if source_type == "notice_np" else EXPRESS_OR_SOURCES

        print(f"\n{'='*70}")
        print(f"  {code} — {len(factor_dates)} dates, {len(sources)} source candidates")
        print(f"{'='*70}")

        results_all = {}
        for src_name, src_fields in sources.items():
            named_frames = [(f, matrices[f]) for f in src_fields if not matrices[f].empty]
            if not named_frames:
                print(f"  {src_name:50s} SKIP (no data)")
                continue

            spears = []
            n_common_list = []
            for dt in factor_dates:
                T = pd.Timestamp(dt)

                # Build merged PIT for this source (cached per matrix+date)
                notice_pit = pit_fast_slice(T, named_frames)
                if notice_pit.empty:
                    spears.append(np.nan)
                    n_common_list.append(0)
                    continue

                # Compute factor
                if calc_name == "ep_q_fast":
                    tv_pit = pit_slice(matrices[M_TVALUE], T, cache_key=M_TVALUE)
                    if tv_pit.empty:
                        spears.append(np.nan)
                        n_common_list.append(0)
                        continue
                    tval_series = tv_pit.iloc[-1] if len(tv_pit) > 0 else pd.Series(dtype="float64")
                    fv = calc_ep_q_fast(notice_pit, tval_series)

                elif calc_name in ("roa_q_fast", "roa_q_delta_fast", "roa_q_g_yoy_fast"):
                    assets_pit = pit_slice(matrices[M_TOT_ASSETS], T, cache_key=M_TOT_ASSETS)
                    if assets_pit.empty:
                        spears.append(np.nan)
                        n_common_list.append(0)
                        continue
                    fv = CALC_FNS[calc_name](notice_pit, assets_pit)

                elif calc_name in ("sale_g_yoy_fast", "sale_q_g_yoy_fast"):
                    fv = CALC_FNS[calc_name](notice_pit)

                else:
                    raise ValueError(f"Unknown calc: {calc_name}")

                sp, nc = smoke_one_date(fv, legacy_dir, dt)
                spears.append(sp)
                n_common_list.append(nc)

            valid = [s for s in spears if np.isfinite(s)]
            if not valid:
                print(f"  {src_name:50s} NO VALID DATES")
                continue

            n_pass = sum(1 for s in valid if s >= 0.90)
            sp_min = min(valid)
            sp_med = np.median(valid)
            sp_max = max(valid)
            avg_n = int(np.mean(n_common_list))
            ok = "PASS" if n_pass == len(valid) else f"{n_pass}/{len(valid)}"
            print(f"  {src_name:50s} min={sp_min:+.4f} med={sp_med:+.4f} max={sp_max:+.4f} n={avg_n:>5d} {ok}")
            results_all[src_name] = {
                "min": sp_min, "med": sp_med, "max": sp_max,
                "n_pass": n_pass, "n_total": len(valid),
                "avg_n": avg_n, "spears": spears,
            }

        # Show best candidate
        if results_all:
            best = max(results_all.items(), key=lambda x: (x[1]["n_pass"], x[1]["min"]))
            print(f"  >>> BEST: {best[0]} ({best[1]['n_pass']}/{best[1]['n_total']} pass, min={best[1]['min']:+.4f})")


if __name__ == "__main__":
    run_ablation()
