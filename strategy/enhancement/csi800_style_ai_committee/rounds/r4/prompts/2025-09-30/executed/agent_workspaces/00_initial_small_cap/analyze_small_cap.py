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
import math
from pathlib import Path

import numpy as np
import pandas as pd


def find_repo_root(start: Path) -> Path:
    for path in [start, *start.parents]:
        if (path / "README.md").exists() and (path / "strategy").exists() and (path / ".data").exists():
            return path
    raise RuntimeError("repo root not found")


ROOT = find_repo_root(Path(__file__).resolve())
ASOF = pd.Timestamp("2025-09-29")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-09-30.json"
OUT_DIR = Path(__file__).resolve().parent


def load_matrix(name: str) -> pd.DataFrame:
    path = ROOT / ".data/matrix" / f"{name}.parquet"
    df = pd.read_parquet(path)
    if isinstance(df.index, pd.MultiIndex):
        names = list(df.index.names)
        ann_level = names.index("ann_date") if "ann_date" in names else 0
        biz_level = names.index("biz_date") if "biz_date" in names else len(names) - 1
        ann = pd.to_datetime(df.index.get_level_values(ann_level))
        biz = pd.to_datetime(df.index.get_level_values(biz_level))
        keep = ann <= ASOF
        df = df.loc[keep].copy()
        df.index = biz[keep]
        df = df.sort_index()
        if df.index.has_duplicates:
            df = df.groupby(level=0).last()
        return df
    df = df.copy()
    df.index = pd.to_datetime(df.index)
    return df.loc[df.index <= ASOF].sort_index()


def last_row(df: pd.DataFrame) -> pd.Series:
    return df.loc[df.index.max()]


def max_drawdown(daily_returns: pd.Series) -> float:
    wealth = (1.0 + daily_returns.dropna()).cumprod()
    if wealth.empty:
        return math.nan
    return float((wealth / wealth.cummax() - 1.0).min())


def ann_vol(daily_returns: pd.Series) -> float:
    return float(daily_returns.dropna().std() * math.sqrt(252))


def pct_return(close: pd.DataFrame, symbols, window: int):
    dates = close.index.drop_duplicates()
    end = dates.max()
    pos = dates.get_loc(end)
    if isinstance(pos, slice):
        pos = pos.stop - 1
    start_pos = max(0, pos - window)
    start = dates[start_pos]
    subset = close.loc[[start, end], list(symbols)]
    ret = subset.loc[end] / subset.loc[start] - 1.0
    return ret.replace([np.inf, -np.inf], np.nan), start, end


def group_daily_returns(close: pd.DataFrame, symbols, window: int) -> pd.Series:
    dates = close.index.drop_duplicates()
    end = dates.max()
    pos = dates.get_loc(end)
    if isinstance(pos, slice):
        pos = pos.stop - 1
    start_pos = max(0, pos - window)
    window_close = close.loc[dates[start_pos:pos + 1], list(symbols)]
    return window_close.pct_change(fill_method=None).mean(axis=1).dropna()


def numeric(v):
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None
        return float(v)
    except Exception:
        return None


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    size = load_matrix("mkt_cn_eq_stock_barra_cne5_1d_size")
    close = load_matrix("ricequant_cn_eq_stock_quote_1d_close")
    turnover = load_matrix("ricequant_cn_eq_stock_turnover_1d_month")
    member = load_matrix("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member")
    index_close = load_matrix("ricequant_cn_eq_index_quote_1d_close")

    member_asof = last_row(member).fillna(0.0)
    universe = member_asof[member_asof > 0.5].index.astype(str).tolist()
    common = sorted(set(universe) & set(size.columns.astype(str)) & set(close.columns.astype(str)))
    size_asof = last_row(size).reindex(common).dropna()
    small_threshold = size_asof.quantile(0.2)
    large_threshold = size_asof.quantile(0.8)
    small = size_asof[size_asof <= small_threshold].index.tolist()
    large = size_asof[size_asof >= large_threshold].index.tolist()
    mid = size_asof[(size_asof > small_threshold) & (size_asof < large_threshold)].index.tolist()

    market_stats = {
        "asof": str(ASOF.date()),
        "universe_n": len(universe),
        "common_with_size_close_n": len(common),
        "small_group_n": len(small),
        "large_group_n": len(large),
        "size_quantiles": {str(k): numeric(v) for k, v in size_asof.quantile([0, 0.2, 0.5, 0.8, 1.0]).items()},
        "returns": {},
        "turnover": {},
    }

    index_col = None
    for c in index_close.columns:
        if "000906" in str(c):
            index_col = c
            break

    for window in [20, 60, 120, 240]:
        small_ret, start, end = pct_return(close, small, window)
        large_ret, _, _ = pct_return(close, large, window)
        uni_ret, _, _ = pct_return(close, common, window)
        small_daily = group_daily_returns(close, small, window)
        large_daily = group_daily_returns(close, large, window)
        uni_daily = group_daily_returns(close, common, window)
        rel_daily = small_daily.align(large_daily, join="inner")[0] - small_daily.align(large_daily, join="inner")[1]

        bench_ret = None
        if index_col is not None and len(index_close) > window:
            idx_dates = index_close.index
            idx_end = idx_dates.max()
            idx_pos = idx_dates.get_loc(idx_end)
            if isinstance(idx_pos, slice):
                idx_pos = idx_pos.stop - 1
            idx_start = idx_dates[max(0, idx_pos - window)]
            bench_ret = numeric(index_close.loc[idx_end, index_col] / index_close.loc[idx_start, index_col] - 1.0)

        market_stats["returns"][str(window)] = {
            "start": str(pd.Timestamp(start).date()),
            "end": str(pd.Timestamp(end).date()),
            "small_equal_return": numeric(small_ret.mean()),
            "large_equal_return": numeric(large_ret.mean()),
            "universe_equal_return": numeric(uni_ret.mean()),
            "small_minus_large": numeric(small_ret.mean() - large_ret.mean()),
            "small_minus_universe": numeric(small_ret.mean() - uni_ret.mean()),
            "benchmark_index_return": bench_ret,
            "small_ann_vol": ann_vol(small_daily),
            "large_ann_vol": ann_vol(large_daily),
            "small_max_drawdown": max_drawdown(small_daily),
            "large_max_drawdown": max_drawdown(large_daily),
            "small_large_daily_spread_ann_vol": ann_vol(rel_daily),
            "valid_small_n": int(small_ret.notna().sum()),
            "valid_large_n": int(large_ret.notna().sum()),
        }

    turn_asof = last_row(turnover).reindex(common)
    market_stats["turnover"] = {
        "universe_mean": numeric(turn_asof.mean()),
        "universe_median": numeric(turn_asof.median()),
        "small_mean": numeric(turn_asof.reindex(small).mean()),
        "small_median": numeric(turn_asof.reindex(small).median()),
        "large_mean": numeric(turn_asof.reindex(large).mean()),
        "large_median": numeric(turn_asof.reindex(large).median()),
        "small_top_decile_share": numeric((turn_asof.reindex(small) >= turn_asof.quantile(0.9)).mean()),
        "large_top_decile_share": numeric((turn_asof.reindex(large) >= turn_asof.quantile(0.9)).mean()),
    }

    factor_rows = []
    for code, item in fp["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        drawdown = analysis.get("drawdown", {})
        style = item.get("style_exposure", {}) or {}
        row = {
            "factor_code": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "latest_non_null": item.get("latest_non_null"),
            "n_symbols": item.get("n_symbols"),
            "style_size": numeric(style.get("size")),
            "style_beta": numeric(style.get("beta")),
            "style_growth": numeric(style.get("growth")),
            "style_value_btop": numeric(style.get("value_btop")),
            "style_earnings_yield": numeric(style.get("earnings_yield")),
            "ic_latest": numeric(ic.get("latest")),
            "ic20_mean": numeric(((ic.get("windows") or {}).get("20") or {}).get("mean")),
            "ic20_ir": numeric(((ic.get("windows") or {}).get("20") or {}).get("ir")),
            "ic60_mean": numeric(((ic.get("windows") or {}).get("60") or {}).get("mean")),
            "ic60_ir": numeric(((ic.get("windows") or {}).get("60") or {}).get("ir")),
            "ic120_mean": numeric(((ic.get("windows") or {}).get("120") or {}).get("mean")),
            "ic120_ir": numeric(((ic.get("windows") or {}).get("120") or {}).get("ir")),
            "dd20_top_relative": numeric((((drawdown.get("windows") or {}).get("20") or {}).get("group_top_relative_drawdown"))),
            "dd60_top_relative": numeric((((drawdown.get("windows") or {}).get("60") or {}).get("group_top_relative_drawdown"))),
            "dd120_top_relative": numeric((((drawdown.get("windows") or {}).get("120") or {}).get("group_top_relative_drawdown"))),
            "dd20_long_short": numeric((((drawdown.get("windows") or {}).get("20") or {}).get("long_short_drawdown"))),
            "dd60_long_short": numeric((((drawdown.get("windows") or {}).get("60") or {}).get("long_short_drawdown"))),
            "dd120_long_short": numeric((((drawdown.get("windows") or {}).get("120") or {}).get("long_short_drawdown"))),
        }
        size_term = 0.0 if row["style_size"] is None else -row["style_size"]
        recent = 0.0 if row["ic20_mean"] is None else row["ic20_mean"]
        medium = 0.0 if row["ic60_mean"] is None else row["ic60_mean"]
        long = 0.0 if row["ic120_mean"] is None else row["ic120_mean"]
        dd_penalty = 0.0 if row["dd20_top_relative"] is None else max(0.0, -row["dd20_top_relative"] - 0.05)
        row["small_cap_alpha_score"] = size_term + 2.0 * recent + 0.8 * medium + 0.4 * long - 2.0 * dd_penalty
        factor_rows.append(row)

    factors = pd.DataFrame(factor_rows)
    factors.to_csv(OUT_DIR / "factor_small_cap_rankings.csv", index=False)

    def clean_records(df: pd.DataFrame, n: int = 20):
        return json.loads(df.head(n).replace({np.nan: None}).to_json(orient="records", force_ascii=False))

    candidates = factors[
        (factors["style_size"].notna())
        & (factors["style_size"] < -0.08)
        & (factors["ic20_mean"].fillna(-9) > 0)
        & (factors["ic_latest"].fillna(-9) > 0)
        & (factors["latest_non_null"].fillna(0) >= 760)
    ].sort_values(["small_cap_alpha_score", "ic20_mean"], ascending=False)

    conservative = candidates[
        (candidates["dd20_top_relative"].fillna(-1) > -0.08)
        & (candidates["dd60_top_relative"].fillna(-1) > -0.10)
    ].sort_values(["small_cap_alpha_score", "ic60_mean"], ascending=False)

    result = {
        "feature_pack_path": str(FEATURE_PACK.relative_to(ROOT)),
        "resource_manifest_path": str(RESOURCE_MANIFEST.relative_to(ROOT)),
        "resource_manifest_counts": {
            "total": len(manifest.get("resources", [])),
            "matrix": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "matrix"),
            "factor_cache": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "factor_cache"),
            "factor_standard": sum(1 for x in manifest.get("resources", []) if x.get("source_type") == "factor_standard"),
        },
        "market_stats": market_stats,
        "top_negative_size_exposure": clean_records(factors.sort_values("style_size", ascending=True), 25),
        "top_positive_recent_ic": clean_records(factors.sort_values("ic20_mean", ascending=False), 25),
        "small_cap_alpha_candidates": clean_records(candidates, 25),
        "small_cap_conservative_candidates": clean_records(conservative, 25),
        "liquidity_factor_candidates": clean_records(factors[factors["category"].eq("liquidity")].sort_values("small_cap_alpha_score", ascending=False), 20),
        "size_factor_candidates": clean_records(factors[factors["category"].eq("size")].sort_values("small_cap_alpha_score", ascending=False), 20),
        "rejected_negative_recent_ic_small_exposure": clean_records(
            factors[(factors["style_size"].fillna(0) < -0.08) & (factors["ic20_mean"].fillna(0) <= 0)].sort_values("style_size", ascending=True),
            20,
        ),
    }
    (OUT_DIR / "small_cap_analysis.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({
        "analysis_json": str((OUT_DIR / "small_cap_analysis.json").relative_to(ROOT)),
        "rankings_csv": str((OUT_DIR / "factor_small_cap_rankings.csv").relative_to(ROOT)),
        "small_cap_candidates": [x["factor_code"] for x in result["small_cap_alpha_candidates"][:10]],
        "conservative_candidates": [x["factor_code"] for x in result["small_cap_conservative_candidates"][:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
