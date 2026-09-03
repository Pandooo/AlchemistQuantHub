from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import json
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "README.md").exists() and (p / "quant_core").exists())
ASOF = "2024-11-28"
START = "2023-11-01"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-11-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-11-29.json"
OUT = Path(__file__).with_name("small_cap_research_summary.json")


def finite_float(value):
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(value):
        return None
    return value


def safe_dict_get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def last_row_at_or_before(df: pd.DataFrame, asof: str) -> pd.Series:
    sub = df.loc[df.index <= pd.Timestamp(asof)]
    if sub.empty:
        raise ValueError(f"no rows <= {asof}")
    return sub.iloc[-1]


def group_window_stats(close: pd.DataFrame, group_cols: list[str], index_close: pd.Series) -> dict:
    out = {}
    group_close = close[group_cols].dropna(how="all")
    daily_group_ret = group_close.pct_change(fill_method=None).mean(axis=1, skipna=True)
    index_daily_ret = index_close.pct_change(fill_method=None).reindex(daily_group_ret.index)
    for label, n in {"20": 20, "60": 60, "120": 120, "252": 252}.items():
        if len(group_close) <= n:
            out[label] = {"status": "insufficient_rows", "rows": int(len(group_close))}
            continue
        start_px = group_close.iloc[-(n + 1)]
        end_px = group_close.iloc[-1]
        stock_rets = (end_px / start_px - 1).replace([np.inf, -np.inf], np.nan).dropna()
        idx = index_close.reindex(group_close.index).dropna()
        idx_ret = None
        if len(idx) > n:
            idx_ret = finite_float(idx.iloc[-1] / idx.iloc[-(n + 1)] - 1)
        g_daily = daily_group_ret.iloc[-n:].dropna()
        i_daily = index_daily_ret.iloc[-n:].dropna()
        rel_daily = (g_daily - i_daily.reindex(g_daily.index)).dropna()
        out[label] = {
            "count": int(stock_rets.shape[0]),
            "equal_weight_return": finite_float(stock_rets.mean()),
            "median_return": finite_float(stock_rets.median()),
            "index_return": idx_ret,
            "relative_return_vs_csi800": finite_float(stock_rets.mean() - idx_ret) if idx_ret is not None else None,
            "annualized_vol": finite_float(g_daily.std(ddof=1) * np.sqrt(252)) if len(g_daily) > 2 else None,
            "relative_daily_vol": finite_float(rel_daily.std(ddof=1) * np.sqrt(252)) if len(rel_daily) > 2 else None,
        }
    return out


def turnover_bucket_stats(turnover: pd.DataFrame, small_cols: list[str], large_cols: list[str]) -> dict:
    latest = last_row_at_or_before(turnover, ASOF)
    hist = turnover.loc[turnover.index <= pd.Timestamp(ASOF)].tail(252)
    out = {}
    for name, cols in {"small": small_cols, "large": large_cols}.items():
        current = latest[cols].replace([np.inf, -np.inf], np.nan).dropna()
        daily_median = hist[cols].median(axis=1, skipna=True).dropna()
        percentile = None
        if len(daily_median) > 10 and not current.empty:
            percentile = finite_float((daily_median <= current.median()).mean())
        out[name] = {
            "count": int(current.shape[0]),
            "latest_median": finite_float(current.median()),
            "latest_mean": finite_float(current.mean()),
            "latest_p90": finite_float(current.quantile(0.9)) if not current.empty else None,
            "latest_max": finite_float(current.max()) if not current.empty else None,
            "fixed_bucket_1y_percentile": percentile,
        }
    return out


def factor_table(feature: dict) -> pd.DataFrame:
    rows = []
    for code, info in feature["factor_summaries"].items():
        analysis = info.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        style = info.get("style_exposure", {}) or {}
        row = {
            "factor": code,
            "category": info.get("category"),
            "display_name": info.get("display_name"),
            "status": info.get("status"),
            "last_observed_date": info.get("last_observed_date"),
            "latest_non_null": info.get("latest_non_null"),
            "coverage_20": safe_dict_get(info, ["windows", "20", "coverage"]),
            "coverage_60": safe_dict_get(info, ["windows", "60", "coverage"]),
            "coverage_120": safe_dict_get(info, ["windows", "120", "coverage"]),
            "size_exp": finite_float(style.get("size")),
            "beta_exp": finite_float(style.get("beta")),
            "growth_exp": finite_float(style.get("growth")),
            "earnings_yield_exp": finite_float(style.get("earnings_yield")),
            "value_btop_exp": finite_float(style.get("value_btop")),
            "ic_latest": finite_float(ic.get("latest")),
            "ic20_mean": finite_float(safe_dict_get(ic, ["windows", "20", "mean"])),
            "ic20_ir": finite_float(safe_dict_get(ic, ["windows", "20", "ir"])),
            "ic60_mean": finite_float(safe_dict_get(ic, ["windows", "60", "mean"])),
            "ic60_ir": finite_float(safe_dict_get(ic, ["windows", "60", "ir"])),
            "ic120_mean": finite_float(safe_dict_get(ic, ["windows", "120", "mean"])),
            "ic120_ir": finite_float(safe_dict_get(ic, ["windows", "120", "ir"])),
            "dd20_top_rel": finite_float(safe_dict_get(dd, ["windows", "20", "group_top_relative_drawdown"])),
            "dd60_top_rel": finite_float(safe_dict_get(dd, ["windows", "60", "group_top_relative_drawdown"])),
            "dd120_top_rel": finite_float(safe_dict_get(dd, ["windows", "120", "group_top_relative_drawdown"])),
            "score_path": info.get("score_path"),
            "source_path": info.get("source_path"),
        }
        rows.append(row)
    df = pd.DataFrame(rows)
    for col in [
        "coverage_20",
        "coverage_60",
        "coverage_120",
        "size_exp",
        "beta_exp",
        "growth_exp",
        "earnings_yield_exp",
        "value_btop_exp",
        "ic_latest",
        "ic20_mean",
        "ic20_ir",
        "ic60_mean",
        "ic60_ir",
        "ic120_mean",
        "ic120_ir",
        "dd20_top_rel",
        "dd60_top_rel",
        "dd120_top_rel",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["small_cap_alignment"] = -df["size_exp"]
    df["recent_ic_blend"] = df[["ic20_mean", "ic60_mean", "ic120_mean"]].mul([0.5, 0.35, 0.15], axis=1).sum(axis=1, min_count=1)
    df["drawdown_penalty"] = df[["dd20_top_rel", "dd60_top_rel"]].min(axis=1)
    df["small_research_score"] = (
        df["small_cap_alignment"].fillna(0) * 0.45
        + df["recent_ic_blend"].fillna(0) * 1.8
        + df["coverage_20"].fillna(0) * 0.10
        + df["drawdown_penalty"].fillna(0) * 0.25
    )
    return df


def records(df: pd.DataFrame, limit: int) -> list[dict]:
    return json.loads(df.head(limit).replace({np.nan: None}).to_json(orient="records", force_ascii=False))


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    adapter = MatrixAdapter(code_style="ricequant", auto_update=False)
    universe_name = "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"
    size_name = "mkt_cn_eq_stock_barra_cne5_1d_size"
    close_name = "ricequant_cn_eq_stock_quote_1d_close"
    turnover_name = "ricequant_cn_eq_stock_turnover_1d_month"
    index_close_name = "ricequant_cn_eq_index_quote_1d_close"

    universe = adapter.get_matrix(universe_name, start=START, end=ASOF, warn_stale=False)
    universe_row = last_row_at_or_before(universe, ASOF)
    symbols = universe_row[universe_row.fillna(0) > 0].index.astype(str).tolist()

    size = adapter.get_matrix(size_name, start=START, end=ASOF, columns=symbols, warn_stale=False)
    size_row = last_row_at_or_before(size, ASOF).dropna()
    eligible = size_row.index.intersection(symbols)
    q20 = size_row.loc[eligible].quantile(0.2)
    q80 = size_row.loc[eligible].quantile(0.8)
    small_cols = size_row.loc[eligible][size_row.loc[eligible] <= q20].index.astype(str).tolist()
    large_cols = size_row.loc[eligible][size_row.loc[eligible] >= q80].index.astype(str).tolist()

    close = adapter.get_matrix(close_name, start=START, end=ASOF, columns=symbols, warn_stale=False)
    index_close = adapter.get_matrix(index_close_name, start=START, end=ASOF, warn_stale=False)
    index_col = "000906.XSHG" if "000906.XSHG" in index_close.columns else [c for c in index_close.columns if "000906" in str(c)][0]
    idx_series = index_close[index_col].dropna()

    turnover = adapter.get_matrix(turnover_name, start=START, end=ASOF, columns=symbols, warn_stale=False)
    ftab = factor_table(feature)
    ok = ftab[(ftab["status"] == "ok") & (ftab["last_observed_date"] <= ASOF)].copy()
    small_screen = ok[(ok["size_exp"].notna()) & (ok["size_exp"] < -0.12)].sort_values(
        ["small_research_score", "ic20_mean", "ic60_mean"], ascending=False
    )
    pure_size = ok[ok["category"].eq("size")].sort_values(["small_cap_alignment", "recent_ic_blend"], ascending=False)
    liquidity = ok[ok["category"].eq("liquidity")].sort_values(["small_research_score", "ic20_mean"], ascending=False)
    strong_recent = ok.sort_values(["ic20_mean", "ic60_mean"], ascending=False)
    negative_recent = ok.sort_values(["ic20_mean", "ic60_mean"], ascending=True)

    summary = {
        "asof_date": ASOF,
        "resources": {
            "feature_pack": str(FEATURE_PACK.relative_to(ROOT)),
            "resource_manifest": str(RESOURCE_MANIFEST.relative_to(ROOT)),
            "matrix_resources_read": [
                r for r in manifest["resources"] if r.get("source_type") == "matrix" and r.get("role") in {"universe", "size", "stock_close", "turnover_month", "index_close"}
            ],
        },
        "size_bucket": {
            "universe_count": len(symbols),
            "size_non_null": int(size_row.loc[eligible].shape[0]),
            "small_count": len(small_cols),
            "large_count": len(large_cols),
            "small_size_max": finite_float(size_row.loc[small_cols].max()),
            "large_size_min": finite_float(size_row.loc[large_cols].min()),
            "asof_size_quantiles": {
                "q20": finite_float(q20),
                "q50": finite_float(size_row.loc[eligible].quantile(0.5)),
                "q80": finite_float(q80),
            },
        },
        "small_vs_large_returns": {
            "small_bucket": group_window_stats(close, small_cols, idx_series),
            "large_bucket": group_window_stats(close, large_cols, idx_series),
        },
        "turnover_bucket": turnover_bucket_stats(turnover, small_cols, large_cols),
        "feature_pack_market_state": feature["market_state"],
        "feature_pack_small_style": feature["style_state"]["styles"]["small_cap"],
        "factor_screen": {
            "top_small_aligned": records(small_screen, 25),
            "pure_size_factors": records(pure_size, 10),
            "liquidity_factors": records(liquidity, 10),
            "strong_recent_ic": records(strong_recent, 15),
            "weak_recent_ic": records(negative_recent, 15),
        },
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "small_candidates": records(small_screen, 8)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
