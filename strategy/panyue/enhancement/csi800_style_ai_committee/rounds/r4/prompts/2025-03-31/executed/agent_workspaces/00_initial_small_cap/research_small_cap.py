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


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2025-03-28")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-03-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-03-31.json"
OUT = Path(__file__).with_name("small_cap_research_summary.json")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _normalise_date_index(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        idx = pd.to_datetime(df.index.get_level_values(-1))
        ann = pd.to_datetime(df.index.get_level_values(0))
        df = df[(ann <= ASOF) & (idx <= ASOF)].copy()
        df.index = idx[(ann <= ASOF) & (idx <= ASOF)]
    else:
        df = df.copy()
        df.index = pd.to_datetime(df.index)
        df = df[df.index <= ASOF]
    return df.sort_index()


def load_matrix(name: str) -> pd.DataFrame:
    return _normalise_date_index(pd.read_parquet(ROOT / ".data/matrix" / f"{name}.parquet"))


def latest_row(df: pd.DataFrame) -> pd.Series:
    return df.loc[df.index.max()]


def portfolio_stats(close: pd.DataFrame, symbols: list[str], benchmark: pd.Series, windows: tuple[int, ...]) -> dict:
    out = {}
    close = close.loc[:, close.columns.intersection(symbols)]
    daily_ret = close.pct_change(fill_method=None)
    ew_ret = daily_ret.mean(axis=1, skipna=True).dropna()
    for window in windows:
        ret_slice = ew_ret.tail(window)
        if ret_slice.empty:
            out[str(window)] = {"status": "empty"}
            continue
        nav = (1.0 + ret_slice).cumprod()
        dd = float((nav / nav.cummax() - 1.0).min())
        bench_ret = benchmark.pct_change(fill_method=None).tail(window).dropna()
        out[str(window)] = {
            "return": float(nav.iloc[-1] - 1.0),
            "ann_vol": float(ret_slice.std(ddof=0) * np.sqrt(252)),
            "max_drawdown": dd,
            "benchmark_return": float((1.0 + bench_ret).prod() - 1.0) if not bench_ret.empty else None,
            "excess_vs_benchmark": float((nav.iloc[-1] - 1.0) - ((1.0 + bench_ret).prod() - 1.0)) if not bench_ret.empty else None,
            "n_daily_returns": int(ret_slice.shape[0]),
        }
    return out


def factor_candidate_table(feature_pack: dict) -> list[dict]:
    rows = []
    for code, item in feature_pack["factor_summaries"].items():
        if item.get("status") != "ok":
            continue
        style_size = item.get("style_exposure", {}).get("size")
        ic = item.get("analysis", {}).get("ic_series", {}).get("windows", {})
        dd = item.get("analysis", {}).get("drawdown", {}).get("windows", {})
        if style_size is None:
            continue
        rows.append(
            {
                "factor": code,
                "display_name": item.get("display_name"),
                "category": item.get("category"),
                "size_exposure": style_size,
                "ic20": ic.get("20", {}).get("mean"),
                "ic60": ic.get("60", {}).get("mean"),
                "ic120": ic.get("120", {}).get("mean"),
                "ir20": ic.get("20", {}).get("ir"),
                "group_dd20": dd.get("20", {}).get("group_top_relative_drawdown"),
                "group_dd60": dd.get("60", {}).get("group_top_relative_drawdown"),
                "coverage20": item.get("windows", {}).get("20", {}).get("coverage"),
                "latest_non_null": item.get("latest_non_null"),
                "score_path": item.get("score_path"),
                "source_path": item.get("source_path"),
            }
        )
    df = pd.DataFrame(rows)
    small = df[df["size_exposure"] < -0.04].copy()
    for c in ["ic20", "ic60", "ic120", "group_dd20", "group_dd60", "coverage20"]:
        small[c] = pd.to_numeric(small[c], errors="coerce")
    small["score"] = (
        small["ic20"].fillna(0) * 0.45
        + small["ic60"].fillna(0) * 0.35
        + small["ic120"].fillna(0) * 0.20
        + small["size_exposure"].abs() * 0.05
        + small["coverage20"].fillna(0) * 0.03
        + small["group_dd20"].fillna(-0.5).clip(lower=-0.5) * 0.08
    )
    cols = [
        "factor",
        "display_name",
        "category",
        "score",
        "size_exposure",
        "ic20",
        "ic60",
        "ic120",
        "ir20",
        "group_dd20",
        "group_dd60",
        "coverage20",
        "latest_non_null",
        "score_path",
        "source_path",
    ]
    return small.sort_values(["score", "ic20"], ascending=False)[cols].head(30).to_dict("records")


def factor_lookup(feature_pack: dict, codes: list[str]) -> dict:
    out = {}
    for code in codes:
        item = feature_pack["factor_summaries"].get(code)
        if not item:
            continue
        out[code] = {
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "style_exposure": item.get("style_exposure"),
            "ic_windows": item.get("analysis", {}).get("ic_series", {}).get("windows"),
            "drawdown_windows": item.get("analysis", {}).get("drawdown", {}).get("windows"),
            "coverage_windows": item.get("windows"),
            "latest_non_null": item.get("latest_non_null"),
            "score_path": item.get("score_path"),
            "source_path": item.get("source_path"),
        }
    return out


def main() -> None:
    feature_pack = _load_json(FEATURE_PACK)
    manifest = _load_json(RESOURCE_MANIFEST)

    size = load_matrix("mkt_cn_eq_stock_barra_cne5_1d_size")
    close = load_matrix("ricequant_cn_eq_stock_quote_1d_close")
    universe = load_matrix("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member")
    turnover = load_matrix("ricequant_cn_eq_stock_turnover_1d_month")
    industry = load_matrix("gild_cn_eq_stock_industry_zx1_firstindustrycode")
    index_close = load_matrix("ricequant_cn_eq_index_quote_1d_close")

    member = latest_row(universe)
    universe_symbols = member[member == 1].index.astype(str).tolist()
    size_row = latest_row(size).reindex(universe_symbols).dropna()
    small_symbols = size_row.nsmallest(max(1, int(len(size_row) * 0.2))).index.astype(str).tolist()
    large_symbols = size_row.nlargest(max(1, int(len(size_row) * 0.2))).index.astype(str).tolist()
    bench = index_close["000906.XSHG"] if "000906.XSHG" in index_close.columns else index_close.iloc[:, 0]

    turnover_row = latest_row(turnover).reindex(universe_symbols)
    small_turn = turnover_row.reindex(small_symbols).dropna()
    large_turn = turnover_row.reindex(large_symbols).dropna()
    industry_row = latest_row(industry).reindex(universe_symbols)

    summary = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "universe_count": int(len(universe_symbols)),
        "matrix_dates": {
            "size": str(size.index.max().date()),
            "close": str(close.index.max().date()),
            "universe": str(universe.index.max().date()),
            "turnover": str(turnover.index.max().date()),
            "industry": str(industry.index.max().date()),
            "index_close": str(index_close.index.max().date()),
        },
        "small_group": {
            "method": "CNE5 size exposure bottom 20pct within CSI800 at asof",
            "n": len(small_symbols),
            "size_mean": float(size_row.reindex(small_symbols).mean()),
            "size_median": float(size_row.reindex(small_symbols).median()),
            "turnover_month_mean": float(small_turn.mean()),
            "turnover_month_median": float(small_turn.median()),
            "top_industries": industry_row.reindex(small_symbols).astype(str).value_counts(dropna=False).head(8).to_dict(),
        },
        "large_group": {
            "method": "CNE5 size exposure top 20pct within CSI800 at asof",
            "n": len(large_symbols),
            "size_mean": float(size_row.reindex(large_symbols).mean()),
            "size_median": float(size_row.reindex(large_symbols).median()),
            "turnover_month_mean": float(large_turn.mean()),
            "turnover_month_median": float(large_turn.median()),
            "top_industries": industry_row.reindex(large_symbols).astype(str).value_counts(dropna=False).head(8).to_dict(),
        },
        "universe_turnover": {
            "mean": float(turnover_row.mean()),
            "median": float(turnover_row.median()),
            "feature_pack_median_turnover_percentile_2y": feature_pack["market_state"]["turnover"].get("median_turnover_percentile_2y"),
        },
        "small_group_performance": portfolio_stats(close, small_symbols, bench, (20, 60, 120, 240)),
        "large_group_performance": portfolio_stats(close, large_symbols, bench, (20, 60, 120, 240)),
        "benchmark_windows_from_feature_pack": feature_pack["market_state"]["returns"]["benchmark"]["return_windows"],
        "style_state_small_cap": feature_pack["style_state"]["styles"]["small_cap"],
        "market_state_extract": {
            "fed_model": feature_pack["market_state"]["fed_model"],
            "turnover": feature_pack["market_state"]["turnover"],
            "index_valuation": feature_pack["market_state"]["index_indicators"],
        },
        "top_small_exposure_factor_candidates": factor_candidate_table(feature_pack),
        "factor_details": factor_lookup(
            feature_pack,
            [
                "AMOUNT_MONTHEND",
                "AMOUNT_1M",
                "MIN_AMOUNT_5D",
                "EP_OLS_TTM",
                "BP_LOG_OLS_RESID",
                "CFP_LOG_OLS_RESID",
                "PB_ROE",
                "REVERSE_12M_NONLIMIT",
                "REVERSE_12M",
                "MKT_CAP",
                "SM_MKT_CAP",
                "TURNOVER_MA20",
                "QUALITY_VALUE_BLEND",
            ],
        ),
        "resource_counts": {
            "manifest_resources": len(manifest.get("resources", [])),
            "factor_cache": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "factor_cache"),
            "factor_standard": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "factor_standard"),
            "matrix": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "matrix"),
        },
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT), "candidate_count": len(summary["top_small_exposure_factor_candidates"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
