#!/usr/bin/env python3
"""Build factor-derived matrices for legacy_whf_factors_daily.

Pre-computes base financial indicators (TTM, single-Q, growth, ratio) as
source_type:factor matrices.  These replace per-bar repeated computation
in factor.py, letting factor classes consume them directly via Dependency.

Usage:
    .venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/exploration/build_factor_matrices.py
    .venv/bin/python3 ... --groups ttm q growth
    .venv/bin/python3 ... --force
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))

from quant_core.data.matrix import MatrixAdapter, MatrixBuilder  # noqa: E402

MATRIX_ROOT = PROJECT_ROOT / ".data" / "matrix"
OWNER_CODE = "legacy_whf_factors_daily"
REBUILD_HINT = (
    ".venv/bin/python3 factor/research/panyue/legacy_whf_factors_daily/"
    "exploration/build_factor_matrices.py"
)

# ── Source matrix names ──────────────────────────────────────────────────

_M_NP_PARENT_Q = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_M_NP_DEDUCT = "ricequant_cn_eq_stock_fin_is_all_adjusted_net_profit"
_M_OPER_REVENUE_Q = "ricequant_cn_eq_stock_fin_is_all_operating_revenue"
_M_OPER_PROFIT_Q = "ricequant_cn_eq_stock_fin_is_all_profit_from_operation"
_M_CFO_Q = "ricequant_cn_eq_stock_fin_cf_all_cash_flow_from_operating_activities"
_M_EQUITY_PARENT = "ricequant_cn_eq_stock_fin_bs_all_equity_parent_company"
_M_TOTAL_ASSETS = "ricequant_cn_eq_stock_fin_bs_all_total_assets"

_QUARTER_END_MMDD = {"0331", "0630", "0930", "1231"}


# ── PIT helpers (adapted from legacy_single build_temp_matrices.py) ──────

def _pit_resolve_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    """MultiIndex(ann_date, biz_date) → biz_date × stock, last revision."""
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        return df
    biz_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(1)))
    ann_values = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(0)))
    quarter_mask = biz_values.strftime("%m%d").isin(_QUARTER_END_MMDD)
    if not bool(np.any(quarter_mask)):
        return pd.DataFrame(dtype=float)
    positions = np.flatnonzero(quarter_mask)
    order = np.lexsort((ann_values.asi8[positions], biz_values.asi8[positions]))
    ordered = df.iloc[positions[order]]
    ordered_biz = pd.DatetimeIndex(biz_values[positions][order], name="biz_date")
    out = ordered.groupby(ordered_biz, sort=True).last()
    out.columns.name = df.columns.name
    return out.reindex(columns=df.columns)


def _report_period_lag_label(dt: pd.Timestamp, quarters: int):
    quarter_ends = ("0331", "0630", "0930", "1231")
    mmdd = dt.strftime("%m%d")
    if mmdd not in quarter_ends:
        return pd.NaT
    absolute_quarter = dt.year * 4 + quarter_ends.index(mmdd)
    lagged = absolute_quarter - quarters
    year = lagged // 4
    return pd.Timestamp(f"{year}{quarter_ends[lagged % 4]}")


def _report_period_lag_frame(values: pd.DataFrame, quarters: int) -> pd.DataFrame:
    if values.empty:
        return values
    source = values.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=values.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    lag_index = pd.DatetimeIndex(
        [_report_period_lag_label(pd.Timestamp(x), quarters)
         for x in pd.DatetimeIndex(pd.to_datetime(values.index))],
        name=values.index.name,
    )
    out = source.reindex(lag_index)
    out.index = values.index
    return out.reindex(columns=values.columns)


def _recover_ann_dates(source_matrix: pd.DataFrame) -> dict[tuple, pd.Timestamp]:
    """(biz_date, stock) → min ann_date from raw PIT matrix."""
    if not isinstance(source_matrix.index, pd.MultiIndex):
        return {}
    biz_vals = pd.DatetimeIndex(pd.to_datetime(source_matrix.index.get_level_values(1)))
    quarter_mask = biz_vals.strftime("%m%d").isin(_QUARTER_END_MMDD)
    subset = source_matrix.loc[quarter_mask]
    if subset.empty:
        return {}
    long = subset.stack(future_stack=True).reset_index()
    long.columns = ["ann_date", "biz_date", "stock", "value"]
    long = long.dropna(subset=["value"])
    long["ann_date"] = pd.to_datetime(long["ann_date"])
    long["biz_date"] = pd.to_datetime(long["biz_date"])
    return dict(long.groupby(["biz_date", "stock"])["ann_date"].min().items())


def _build_pit_multiindex(
    ratio: pd.DataFrame, ann_map: dict[tuple, pd.Timestamp],
) -> pd.DataFrame:
    """biz_date × stock → MultiIndex(ann_date, biz_date) × stock sparse panel."""
    rows = []
    for biz_date in ratio.index:
        biz_ts = pd.Timestamp(biz_date)
        for stock in ratio.columns:
            val = ratio.at[biz_date, stock]
            if pd.isna(val):
                continue
            ann_ts = ann_map.get((biz_ts, stock))
            if ann_ts is None:
                ann_ts = biz_ts + pd.DateOffset(months=4)
            rows.append((ann_ts, biz_ts, stock, val))
    if not rows:
        return pd.DataFrame(dtype=float)
    long = pd.DataFrame(rows, columns=["ann_date", "biz_date", "symbol", "value"])
    pivot = long.pivot_table(
        index=["ann_date", "biz_date"], columns="symbol", values="value", aggfunc="last",
    )
    pivot.index.names = ["ann_date", "biz_date"]
    return pivot


# ── Core computations (vectorized panel-level) ───────────────────────────

def _ttm_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD cumulative → TTM at each report period.

    TTM(Q) = YTD(Q) + Annual(prev_year) - YTD(same_Q_prev_year).
    Q4 is annual directly.  Missing components → NaN.
    """
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    lag_2q = _report_period_lag_frame(source, 2)
    lag_3q = _report_period_lag_frame(source, 3)
    lag_4q = _report_period_lag_frame(source, 4)

    out = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "1231"] = source.loc[mmdd == "1231"]
    out.loc[mmdd == "0930"] = (
        source.loc[mmdd == "0930"].values
        + lag_3q.loc[mmdd == "0930"].values
        - lag_4q.loc[mmdd == "0930"].values
    )
    out.loc[mmdd == "0630"] = (
        source.loc[mmdd == "0630"].values
        + lag_2q.loc[mmdd == "0630"].values
        - lag_4q.loc[mmdd == "0630"].values
    )
    out.loc[mmdd == "0331"] = (
        source.loc[mmdd == "0331"].values
        + lag_1q.loc[mmdd == "0331"].values
        - lag_4q.loc[mmdd == "0331"].values
    )
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _single_q_from_ytd(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD cumulative → single-quarter at each report period.

    Q1 = YTD directly; other quarters = YTD(current) - YTD(prev_quarter).
    """
    if ytd.empty:
        return ytd
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    source = source.sort_index()
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()

    lag_1q = _report_period_lag_frame(source, 1)
    out = source - lag_1q
    mmdd = source.index.strftime("%m%d")
    out.loc[mmdd == "0331"] = source.loc[mmdd == "0331"]
    out.columns.name = source.columns.name
    return out.reindex(index=ytd.index, columns=ytd.columns)


def _growth_yoy(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD cumulative → TTM YOY growth rate at each report period."""
    ttm = _ttm_from_ytd(ytd)
    lag_4q = _report_period_lag_frame(ttm, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        growth = (ttm - lag_4q) / lag_4q.abs()
    growth = growth.replace([np.inf, -np.inf], np.nan)
    return growth


def _growth_q_yoy(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD cumulative → single-Q YOY growth rate at each report period."""
    q = _single_q_from_ytd(ytd)
    lag_4q = _report_period_lag_frame(q, 4)
    with np.errstate(divide="ignore", invalid="ignore"):
        growth = (q - lag_4q) / lag_4q.abs()
    growth = growth.replace([np.inf, -np.inf], np.nan)
    return growth


def _ttm_growth_zscore(ytd: pd.DataFrame) -> pd.DataFrame:
    """YTD cumulative → TTM growth Z-score (current growth vs 8-quarter history)."""
    ttms = []
    source = ytd.copy()
    source.index = pd.DatetimeIndex(pd.to_datetime(source.index), name=ytd.index.name)
    if source.index.has_duplicates:
        source = source.groupby(level=0, sort=True).last()
    source = source.sort_index()

    for offset in range(9):
        lag = _report_period_lag_frame(source, offset)
        lag_annual = _report_period_lag_frame(source, offset + 4)
        mmdd = source.index.strftime("%m%d")

        ttm = pd.DataFrame(np.nan, index=source.index, columns=source.columns, dtype=float)
        cur = _report_period_lag_frame(source, offset)
        prev_annual_for_q1 = _report_period_lag_frame(source, offset + 1)
        prev_annual_for_q2 = _report_period_lag_frame(source, offset + 2)
        prev_annual_for_q3 = _report_period_lag_frame(source, offset + 3)
        prev_annual_for_q4 = _report_period_lag_frame(source, offset + 4)

        ttm.loc[mmdd == "1231"] = cur.loc[mmdd == "1231"]
        for q, q_lag_to_annual in [("0930", 3), ("0630", 2), ("0331", 1)]:
            annual_prev = _report_period_lag_frame(source, offset + q_lag_to_annual)
            same_q_prev = _report_period_lag_frame(source, offset + 4)
            mask = mmdd == q
            if mask.any():
                ttm.loc[mask] = (
                    cur.loc[mask].values
                    + annual_prev.loc[mask].values
                    - same_q_prev.loc[mask].values
                )
        ttms.append(ttm)

    growths = []
    for i in range(8):
        with np.errstate(divide="ignore", invalid="ignore"):
            g = (ttms[i] - ttms[i + 1]) / ttms[i + 1].abs()
        g = g.replace([np.inf, -np.inf], np.nan)
        growths.append(g)

    stacked = np.stack([g.values for g in growths], axis=-1)
    current_g = stacked[:, :, 0]
    mean_g = np.nanmean(stacked, axis=-1)
    std_g = np.nanstd(stacked, axis=-1, ddof=1)
    count = np.isfinite(stacked).sum(axis=-1)

    with np.errstate(divide="ignore", invalid="ignore"):
        zscore = (current_g - mean_g) / std_g
    zscore[count < 4] = np.nan
    zscore[~np.isfinite(zscore)] = np.nan

    result = pd.DataFrame(zscore, index=ttms[0].index, columns=ttms[0].columns, dtype=float)
    return result


def _ratio_q(
    numerator_ytd: pd.DataFrame,
    denominator_biz: pd.DataFrame,
    use_avg_denominator: bool = True,
) -> pd.DataFrame:
    """Single-Q financial ratio (e.g. ROE_Q = NP_Q / avg(Equity))."""
    num_q = _single_q_from_ytd(numerator_ytd)
    if use_avg_denominator:
        lag_1q = _report_period_lag_frame(denominator_biz, 1)
        denom = (denominator_biz + lag_1q) / 2.0
    else:
        denom = denominator_biz
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = num_q / denom.where(denom > 0.0)
    return ratio.replace([np.inf, -np.inf], np.nan)


# ── Matrix spec registry ─────────────────────────────────────────────────

FACTOR_MATRICES = {
    # ── TTM from cumulative ──
    "whf_cn_eq_stock_profit_1d_np_parent_ttm": {
        "group": "ttm",
        "source": _M_NP_PARENT_Q,
        "compute": "ttm",
        "desc": "归母净利润 TTM (from cumulative quarterly NP_PARENT)",
    },
    "whf_cn_eq_stock_profit_1d_np_deduct_ttm": {
        "group": "ttm",
        "source": _M_NP_DEDUCT,
        "compute": "ttm",
        "desc": "扣非归母净利润 TTM (from cumulative quarterly NP_DEDUCT)",
    },
    "whf_cn_eq_stock_profit_1d_oper_revenue_ttm": {
        "group": "ttm",
        "source": _M_OPER_REVENUE_Q,
        "compute": "ttm",
        "desc": "营业收入 TTM (from cumulative quarterly OPER_REVENUE)",
    },
    "whf_cn_eq_stock_profit_1d_oper_profit_ttm": {
        "group": "ttm",
        "source": _M_OPER_PROFIT_Q,
        "compute": "ttm",
        "desc": "营业利润 TTM (from cumulative quarterly OPER_PROFIT)",
    },
    "whf_cn_eq_stock_profit_1d_cfo_ttm": {
        "group": "ttm",
        "source": _M_CFO_Q,
        "compute": "ttm",
        "desc": "经营现金流 TTM (from cumulative quarterly CFO)",
    },

    # ── Single Q from cumulative ──
    "whf_cn_eq_stock_profit_1d_np_parent_q": {
        "group": "q",
        "source": _M_NP_PARENT_Q,
        "compute": "q",
        "desc": "归母净利润单季 (from cumulative NP_PARENT)",
    },
    "whf_cn_eq_stock_profit_1d_np_deduct_q": {
        "group": "q",
        "source": _M_NP_DEDUCT,
        "compute": "q",
        "desc": "扣非归母净利润单季 (from cumulative NP_DEDUCT)",
    },
    "whf_cn_eq_stock_profit_1d_oper_revenue_q": {
        "group": "q",
        "source": _M_OPER_REVENUE_Q,
        "compute": "q",
        "desc": "营业收入单季 (from cumulative OPER_REVENUE)",
    },
    "whf_cn_eq_stock_profit_1d_oper_profit_q": {
        "group": "q",
        "source": _M_OPER_PROFIT_Q,
        "compute": "q",
        "desc": "营业利润单季 (from cumulative OPER_PROFIT)",
    },
    "whf_cn_eq_stock_profit_1d_cfo_q": {
        "group": "q",
        "source": _M_CFO_Q,
        "compute": "q",
        "desc": "经营现金流单季 (from cumulative CFO)",
    },

    # ── Growth YOY (TTM-based) ──
    "whf_cn_eq_stock_growth_1d_np_parent_g_yoy": {
        "group": "growth",
        "source": _M_NP_PARENT_Q,
        "compute": "growth_yoy",
        "desc": "归母净利润 TTM 同比增速",
    },
    "whf_cn_eq_stock_growth_1d_np_deduct_g_yoy": {
        "group": "growth",
        "source": _M_NP_DEDUCT,
        "compute": "growth_yoy",
        "desc": "扣非归母净利润 TTM 同比增速",
    },
    "whf_cn_eq_stock_growth_1d_oper_revenue_g_yoy": {
        "group": "growth",
        "source": _M_OPER_REVENUE_Q,
        "compute": "growth_yoy",
        "desc": "营业收入 TTM 同比增速",
    },
    "whf_cn_eq_stock_growth_1d_oper_profit_g_yoy": {
        "group": "growth",
        "source": _M_OPER_PROFIT_Q,
        "compute": "growth_yoy",
        "desc": "营业利润 TTM 同比增速",
    },
    "whf_cn_eq_stock_growth_1d_cfo_g_yoy": {
        "group": "growth",
        "source": _M_CFO_Q,
        "compute": "growth_yoy",
        "desc": "经营现金流 TTM 同比增速",
    },

    # ── Growth Q YOY (single-Q-based) ──
    "whf_cn_eq_stock_growth_1d_np_parent_q_g_yoy": {
        "group": "growth",
        "source": _M_NP_PARENT_Q,
        "compute": "growth_q_yoy",
        "desc": "归母净利润单季同比增速",
    },
    "whf_cn_eq_stock_growth_1d_np_deduct_q_g_yoy": {
        "group": "growth",
        "source": _M_NP_DEDUCT,
        "compute": "growth_q_yoy",
        "desc": "扣非归母净利润单季同比增速",
    },
    "whf_cn_eq_stock_growth_1d_oper_revenue_q_g_yoy": {
        "group": "growth",
        "source": _M_OPER_REVENUE_Q,
        "compute": "growth_q_yoy",
        "desc": "营业收入单季同比增速",
    },
    "whf_cn_eq_stock_growth_1d_oper_profit_q_g_yoy": {
        "group": "growth",
        "source": _M_OPER_PROFIT_Q,
        "compute": "growth_q_yoy",
        "desc": "营业利润单季同比增速",
    },

    # ── TTM Growth Z-score ──
    "whf_cn_eq_stock_growth_1d_np_parent_ttm_g_zscore": {
        "group": "zscore",
        "source": _M_NP_PARENT_Q,
        "compute": "ttm_g_zscore",
        "desc": "归母净利润 TTM 增速 Z-score (8 季度窗口)",
    },
    "whf_cn_eq_stock_growth_1d_np_deduct_ttm_g_zscore": {
        "group": "zscore",
        "source": _M_NP_DEDUCT,
        "compute": "ttm_g_zscore",
        "desc": "扣非归母净利润 TTM 增速 Z-score",
    },
    "whf_cn_eq_stock_growth_1d_oper_revenue_ttm_g_zscore": {
        "group": "zscore",
        "source": _M_OPER_REVENUE_Q,
        "compute": "ttm_g_zscore",
        "desc": "营业收入 TTM 增速 Z-score",
    },
    "whf_cn_eq_stock_growth_1d_oper_profit_ttm_g_zscore": {
        "group": "zscore",
        "source": _M_OPER_PROFIT_Q,
        "compute": "ttm_g_zscore",
        "desc": "营业利润 TTM 增速 Z-score",
    },

    # ── Financial ratio Q ──
    "whf_cn_eq_stock_profit_1d_roe_q": {
        "group": "ratio",
        "source": _M_NP_PARENT_Q,
        "denominator": _M_EQUITY_PARENT,
        "compute": "ratio_q",
        "desc": "ROE_Q = 归母净利润单季 / avg(归母股东权益)",
    },
    "whf_cn_eq_stock_profit_1d_roa_q": {
        "group": "ratio",
        "source": _M_NP_PARENT_Q,
        "denominator": _M_TOTAL_ASSETS,
        "compute": "ratio_q",
        "desc": "ROA_Q = 归母净利润单季 / avg(总资产)",
    },
    "whf_cn_eq_stock_profit_1d_roe_ex_q": {
        "group": "ratio",
        "source": _M_NP_DEDUCT,
        "denominator": _M_EQUITY_PARENT,
        "compute": "ratio_q",
        "desc": "ROE_EX_Q = 扣非净利润单季 / avg(归母股东权益)",
    },
    "whf_cn_eq_stock_profit_1d_roa_ex_q": {
        "group": "ratio",
        "source": _M_NP_DEDUCT,
        "denominator": _M_TOTAL_ASSETS,
        "compute": "ratio_q",
        "desc": "ROA_EX_Q = 扣非净利润单季 / avg(总资产)",
    },
}

ALL_GROUPS = sorted(set(v["group"] for v in FACTOR_MATRICES.values()))


# ── Build dispatch ───────────────────────────────────────────────────────

def _load_source(name: str) -> pd.DataFrame:
    path = MATRIX_ROOT / f"{name}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Source matrix not found: {path}")
    return pd.read_parquet(path)


def build_one(
    matrix_name: str, spec: dict, *, force: bool,
) -> dict:
    """Build a single factor matrix."""
    source_name = spec["source"]
    compute = spec["compute"]

    source_raw = _load_source(source_name)
    ann_map = _recover_ann_dates(source_raw)
    source_biz = _pit_resolve_by_biz(source_raw).apply(pd.to_numeric, errors="coerce")

    if compute == "ttm":
        result_biz = _ttm_from_ytd(source_biz)
    elif compute == "q":
        result_biz = _single_q_from_ytd(source_biz)
    elif compute == "growth_yoy":
        result_biz = _growth_yoy(source_biz)
    elif compute == "growth_q_yoy":
        result_biz = _growth_q_yoy(source_biz)
    elif compute == "ttm_g_zscore":
        result_biz = _ttm_growth_zscore(source_biz)
    elif compute == "ratio_q":
        denom_raw = _load_source(spec["denominator"])
        denom_biz = _pit_resolve_by_biz(denom_raw).apply(pd.to_numeric, errors="coerce")
        result_biz = _ratio_q(source_biz, denom_biz)
        ann_map_denom = _recover_ann_dates(denom_raw)
        ann_map.update(ann_map_denom)
    else:
        raise ValueError(f"Unknown compute type: {compute}")

    result_biz = result_biz.dropna(how="all")
    if result_biz.empty:
        return {"matrix": matrix_name, "action": "skip_empty"}

    pit_panel = _build_pit_multiindex(result_biz, ann_map)
    if pit_panel.empty:
        return {"matrix": matrix_name, "action": "skip_empty_pit"}

    upstream = [source_name]
    if "denominator" in spec:
        upstream.append(spec["denominator"])

    builder = MatrixBuilder(matrix_root=MATRIX_ROOT)
    path = builder.build_factor_frame(
        matrix_df=pit_panel,
        matrix_name=matrix_name,
        md_meta={
            "matrix_source": f"factor-derived from {', '.join(upstream)}",
            "transform_desc": spec["desc"],
            "source_type": "factor",
            "raw_fields": upstream,
            "extract_snippet": f"build_factor_matrices.py::{matrix_name}",
            "scope": "A 股全市场",
            "frequency": "PIT (MultiIndex ann_date × biz_date)",
            "known_limitations": [
                "last-revision 口径 (同 biz_date 取最新 ann_date 修订)",
                "TTM 计算在缺失前期季报时输出 NaN (不做外推填充)",
            ],
        },
        owner_code=OWNER_CODE,
        rebuild_hint=REBUILD_HINT,
        upstream_matrices=upstream,
        user="agent",
        version="v1",
        rebuild_catalog_after=False,
    )

    return {
        "matrix": matrix_name,
        "action": "built",
        "shape": list(pit_panel.shape),
        "biz_min": str(result_biz.index.min().date()),
        "biz_max": str(result_biz.index.max().date()),
        "path": str(path.relative_to(PROJECT_ROOT)),
    }


def main():
    parser = argparse.ArgumentParser(description="Build WHF factor matrices")
    parser.add_argument(
        "--groups", nargs="*", default=ALL_GROUPS,
        help=f"Groups to build (choices: {ALL_GROUPS})",
    )
    parser.add_argument("--force", action="store_true", help="Force rebuild")
    parser.add_argument("--list", action="store_true", help="List matrices and exit")
    args = parser.parse_args()

    if args.list:
        for name, spec in sorted(FACTOR_MATRICES.items()):
            print(f"  [{spec['group']:>7}] {name}")
            print(f"           {spec['desc']}")
        return

    selected = {
        name: spec for name, spec in FACTOR_MATRICES.items()
        if spec["group"] in args.groups
    }

    print(f"Building {len(selected)} factor matrices (groups: {args.groups})...")
    results = []
    for name, spec in sorted(selected.items()):
        print(f"  {name} ...", end=" ", flush=True)
        try:
            result = build_one(name, spec, force=args.force)
            print(result["action"])
            if result["action"] == "built":
                print(f"    shape={result['shape']}, range={result['biz_min']}~{result['biz_max']}")
            results.append(result)
        except Exception as e:
            print(f"FAIL: {e}")
            results.append({"matrix": name, "action": "error", "error": str(e)})

    built = sum(1 for r in results if r["action"] == "built")
    failed = sum(1 for r in results if r["action"] == "error")
    print(f"\nDone: {built} built, {failed} failed, {len(results) - built - failed} skipped")


if __name__ == "__main__":
    main()
