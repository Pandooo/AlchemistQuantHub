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


ROOT = Path(__file__).resolve().parents[12]
ASOF_DATE = "2024-09-27"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-09-30.json"
OUT_JSON = Path(__file__).with_name("growth_research_summary.json")
OUT_CSV = Path(__file__).with_name("growth_factor_screen.csv")


def _win(obj: dict, window: str, key: str, default=np.nan):
    try:
        return obj[window][key]
    except Exception:
        return default


def _analysis_metric(summary: dict, section: str, window: str, key: str, default=np.nan):
    try:
        return summary["analysis"][section]["windows"][window][key]
    except Exception:
        return default


def _latest_score(score_path: Path, asof: str) -> pd.Series:
    df = pd.read_parquet(score_path)
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index, format="mixed")
    df = df.loc[df.index <= pd.Timestamp(asof)]
    if df.empty:
        return pd.Series(dtype=float)
    s = df.iloc[-1]
    s.name = str(df.index[-1].date())
    return s


def _spearman(a: pd.Series, b: pd.Series) -> float | None:
    aligned = pd.concat([a, b], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(aligned) < 50:
        return None
    value = aligned.iloc[:, 0].corr(aligned.iloc[:, 1], method="spearman")
    if pd.isna(value):
        return None
    return float(value)


def _json_clean(value):
    if isinstance(value, float) and (np.isnan(value) or np.isinf(value)):
        return None
    if isinstance(value, dict):
        return {k: _json_clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_clean(v) for v in value]
    return value


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    resources = manifest["resources"]

    cache_paths = {
        r["name"]: ROOT / r["path"]
        for r in resources
        if r.get("source_type") == "factor_cache" and "path" in r
    }

    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", code_style="ricequant", auto_update=False)
    universe = adapter.state_at("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member", ASOF_DATE)
    universe_symbols = universe[universe == 1].index.astype(str).tolist()
    growth = adapter.state_at("mkt_cn_eq_stock_barra_cne5_1d_growth", ASOF_DATE, universe=universe_symbols)
    size = adapter.state_at("mkt_cn_eq_stock_barra_cne5_1d_size", ASOF_DATE, universe=universe_symbols)
    earnyild = adapter.state_at("mkt_cn_eq_stock_barra_cne5_1d_earnyild", ASOF_DATE, universe=universe_symbols)
    btop = adapter.state_at("mkt_cn_eq_stock_barra_cne5_1d_btop", ASOF_DATE, universe=universe_symbols)

    rows: list[dict] = []
    factor_summaries = feature["factor_summaries"]
    for code, s in factor_summaries.items():
        ic = s.get("analysis", {}).get("ic_series", {})
        drawdown = s.get("analysis", {}).get("drawdown", {})
        row = {
            "factor": code,
            "display_name": s.get("display_name"),
            "category": s.get("category"),
            "status": s.get("status"),
            "latest_non_null": s.get("latest_non_null"),
            "coverage_20": _win(s.get("windows", {}), "20", "coverage"),
            "coverage_60": _win(s.get("windows", {}), "60", "coverage"),
            "ic_latest": ic.get("latest"),
            "ic_mean_20": _analysis_metric(s, "ic_series", "20", "mean"),
            "ic_ir_20": _analysis_metric(s, "ic_series", "20", "ir"),
            "ic_mean_60": _analysis_metric(s, "ic_series", "60", "mean"),
            "ic_ir_60": _analysis_metric(s, "ic_series", "60", "ir"),
            "ic_mean_120": _analysis_metric(s, "ic_series", "120", "mean"),
            "ic_ir_120": _analysis_metric(s, "ic_series", "120", "ir"),
            "drawdown_top_rel_20": _analysis_metric(s, "drawdown", "20", "group_top_relative_drawdown"),
            "drawdown_top_rel_60": _analysis_metric(s, "drawdown", "60", "group_top_relative_drawdown"),
            "drawdown_ls_20": _analysis_metric(s, "drawdown", "20", "long_short_drawdown"),
            "growth_exposure_pack": (s.get("style_exposure") or {}).get("growth"),
            "size_exposure_pack": (s.get("style_exposure") or {}).get("size"),
            "earnings_yield_exposure_pack": (s.get("style_exposure") or {}).get("earnings_yield"),
            "value_btop_exposure_pack": (s.get("style_exposure") or {}).get("value_btop"),
        }

        score_path = cache_paths.get(code)
        if score_path and score_path.exists():
            score = _latest_score(score_path, ASOF_DATE).reindex(universe_symbols)
            row["score_latest_date"] = score.name
            row["growth_spearman_check"] = _spearman(score, growth)
            row["size_spearman_check"] = _spearman(score, size)
            row["earnings_yield_spearman_check"] = _spearman(score, earnyild)
            row["btop_spearman_check"] = _spearman(score, btop)
            row["score_non_null_check"] = int(score.notna().sum())
        else:
            row["score_latest_date"] = None
            row["growth_spearman_check"] = None
            row["size_spearman_check"] = None
            row["earnings_yield_spearman_check"] = None
            row["btop_spearman_check"] = None
            row["score_non_null_check"] = 0
        rows.append(row)

    df = pd.DataFrame(rows)
    for col in [
        "coverage_20",
        "ic_mean_20",
        "ic_mean_60",
        "ic_mean_120",
        "ic_ir_20",
        "ic_ir_60",
        "ic_ir_120",
        "drawdown_top_rel_20",
        "growth_exposure_pack",
        "growth_spearman_check",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Value-judgment screen: prefer economically growth-like signals, avoid zero-variance and recent IC crashes.
    growth_like = df[
        (df["coverage_20"] >= 0.90)
        & (df["score_non_null_check"] >= 720)
        & (df["status"] == "ok")
        & (df["category"].isin(["growth", "profit", "sentiment", "momentum", "other"]))
    ].copy()
    growth_like["screen_score"] = (
        growth_like["ic_mean_120"].fillna(0.0) * 1.0
        + growth_like["ic_mean_60"].fillna(0.0) * 0.8
        + growth_like["ic_mean_20"].fillna(0.0) * 0.5
        + growth_like["growth_spearman_check"].fillna(growth_like["growth_exposure_pack"]).fillna(0.0) * 0.25
        + growth_like["drawdown_top_rel_20"].fillna(-0.5) * 0.05
    )
    growth_like.sort_values(
        ["screen_score", "ic_mean_60", "ic_mean_120", "growth_spearman_check"],
        ascending=[False, False, False, False],
        inplace=True,
    )

    df.to_csv(OUT_CSV, index=False)

    focus = {
        "positive_growth_exposure_top15": df.sort_values("growth_spearman_check", ascending=False)[
            [
                "factor",
                "display_name",
                "category",
                "growth_spearman_check",
                "ic_mean_20",
                "ic_mean_60",
                "ic_mean_120",
                "coverage_20",
                "drawdown_top_rel_20",
            ]
        ].head(15).to_dict(orient="records"),
        "growth_category_screen_top20": growth_like.head(20).to_dict(orient="records"),
        "growth_category_recent_ic_bad": df[
            (df["category"] == "growth") & (df["ic_mean_20"] < -0.05)
        ].sort_values("ic_mean_20").head(20).to_dict(orient="records"),
        "zero_variance_or_sparse": df[
            (df["coverage_20"] < 0.10) | (df["score_non_null_check"] < 100)
        ][["factor", "display_name", "category", "coverage_20", "score_non_null_check", "ic_mean_20", "growth_spearman_check"]].to_dict(orient="records"),
    }

    market = feature["market_state"]
    style = feature["style_state"]["styles"]["growth"]["inputs"]["growth"]
    output = {
        "asof_date": ASOF_DATE,
        "universe_count_check": int((universe == 1).sum()),
        "growth_style_state": {
            "latest_cross_section_mean": style["latest_cross_section"]["mean"],
            "latest_cross_section_median": style["latest_cross_section"]["median"],
            "cross_section_mean_percentile_1y": style["cross_section_mean_percentile_1y"],
            "window20_mean": style["cross_section_mean_windows"]["20"]["mean"],
            "window60_mean": style["cross_section_mean_windows"]["60"]["mean"],
            "window120_mean": style["cross_section_mean_windows"]["120"]["mean"],
            "benchmark_weighted_mean": style["benchmark_weighted_mean"],
        },
        "market_state_extract": {
            "benchmark_return_20": market["returns"]["benchmark"]["return_windows"]["20"],
            "benchmark_return_60": market["returns"]["benchmark"]["return_windows"]["60"],
            "benchmark_return_120": market["returns"]["benchmark"]["return_windows"]["120"],
            "benchmark_vol_20": market["returns"]["benchmark"]["vol_windows"]["20"],
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"]["percentile_5y"],
            "pb_ttm_percentile_5y": market["index_indicators"]["pb_ttm"]["percentile_5y"],
            "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
            "fed_spread": market["fed_model"]["fed_spread"],
            "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
            "turnover_percentile_2y": market["turnover"]["median_turnover_percentile_2y"],
            "turnover_latest_median": market["turnover"]["latest_cross_section"]["median"],
            "top_industry_returns_20": market["industry"]["top_industry_returns"]["20"][:5],
            "top_industry_returns_60": market["industry"]["top_industry_returns"]["60"][:5],
        },
        "focus_tables": focus,
    }
    output = _json_clean(output)
    OUT_JSON.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
