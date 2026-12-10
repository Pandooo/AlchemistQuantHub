import json
from pathlib import Path

import pandas as pd


ROOT = Path.cwd()
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-12-31.json"
OUT = Path(__file__).resolve().parent


def _get(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _window_value(summary, metric, window, field):
    return _get(summary, "analysis", metric, "windows", str(window), field)


def build_rows(pack):
    rows = []
    for code, summary in pack["factor_summaries"].items():
        exp = summary.get("style_exposure") or {}
        analysis = summary.get("analysis") or {}
        ic = analysis.get("ic_series") or {}
        dd = analysis.get("drawdown") or {}
        rows.append(
            {
                "factor": code,
                "category": summary.get("category"),
                "display_name": summary.get("display_name"),
                "status": summary.get("status"),
                "latest_non_null": summary.get("latest_non_null"),
                "coverage_20": _get(summary, "windows", "20", "coverage"),
                "coverage_60": _get(summary, "windows", "60", "coverage"),
                "coverage_120": _get(summary, "windows", "120", "coverage"),
                "size_exposure": exp.get("size"),
                "small_cap_exposure": -exp.get("size", 0) if exp.get("size") is not None else None,
                "beta_exposure": exp.get("beta"),
                "growth_exposure": exp.get("growth"),
                "earnings_yield_exposure": exp.get("earnings_yield"),
                "value_btop_exposure": exp.get("value_btop"),
                "ic_latest": ic.get("latest"),
                "ic_last_observed_date": ic.get("last_observed_date"),
                "ic_mean_20": _window_value(summary, "ic_series", 20, "mean"),
                "ic_ir_20": _window_value(summary, "ic_series", 20, "ir"),
                "ic_mean_60": _window_value(summary, "ic_series", 60, "mean"),
                "ic_ir_60": _window_value(summary, "ic_series", 60, "ir"),
                "ic_mean_120": _window_value(summary, "ic_series", 120, "mean"),
                "ic_ir_120": _window_value(summary, "ic_series", 120, "ir"),
                "group_top_dd_20": _window_value(summary, "drawdown", 20, "group_top_relative_drawdown"),
                "group_top_dd_60": _window_value(summary, "drawdown", 60, "group_top_relative_drawdown"),
                "group_top_dd_120": _window_value(summary, "drawdown", 120, "group_top_relative_drawdown"),
                "long_short_dd_20": _window_value(summary, "drawdown", 20, "long_short_drawdown"),
                "long_short_dd_60": _window_value(summary, "drawdown", 60, "long_short_drawdown"),
                "long_short_dd_120": _window_value(summary, "drawdown", 120, "long_short_drawdown"),
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )
    return pd.DataFrame(rows)


def factor_score(row):
    if row["status"] != "ok":
        return -999
    coverage = min(
        x for x in [row["coverage_20"], row["coverage_60"], row["coverage_120"]] if pd.notna(x)
    )
    if coverage < 0.90:
        return -100 + coverage
    small = row["small_cap_exposure"] if pd.notna(row["small_cap_exposure"]) else 0
    recent = 0
    for key, weight in [("ic_mean_20", 0.35), ("ic_mean_60", 0.35), ("ic_mean_120", 0.30)]:
        recent += weight * (row[key] if pd.notna(row[key]) else 0)
    dd_penalty = 0
    for key, weight in [("group_top_dd_20", 0.45), ("group_top_dd_60", 0.35), ("group_top_dd_120", 0.20)]:
        dd_penalty += weight * abs(row[key] if pd.notna(row[key]) else 0)
    return 1.8 * small + 2.5 * recent - 0.6 * dd_penalty


def summarize(pack, df):
    market = pack["market_state"]
    style = pack["style_state"]["styles"]["small_cap"]["inputs"]["size"]
    small_exposure_top = df.sort_values("small_cap_exposure", ascending=False).head(20)
    quality = df[
        (df["status"] == "ok")
        & (df["coverage_20"] >= 0.95)
        & (df["small_cap_exposure"] > 0.10)
    ].copy()
    quality["selection_score"] = quality.apply(factor_score, axis=1)
    top = quality.sort_values("selection_score", ascending=False).head(20)
    anti = df[
        (df["status"] == "ok")
        & (df["coverage_20"] >= 0.95)
        & (df["small_cap_exposure"] < -0.10)
    ].sort_values(["ic_mean_20", "ic_mean_60"], ascending=False).head(12)
    return {
        "asof_date": pack["asof_date"],
        "universe": pack["universe"],
        "market_state_extract": {
            "benchmark_return_windows": market["returns"]["benchmark"]["return_windows"],
            "benchmark_vol_windows": market["returns"]["benchmark"]["vol_windows"],
            "turnover_latest_cross_section": market["turnover"]["latest_cross_section"],
            "turnover_median_percentile_2y": market["turnover"]["median_turnover_percentile_2y"],
            "turnover_median_windows": market["turnover"]["median_turnover_windows"],
            "fed_spread": market["fed_model"]["fed_spread"],
            "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
            "index_pe_percentile_5y": market["index_indicators"]["pe_ttm"]["percentile_5y"],
            "index_dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
        },
        "small_cap_style_extract": {
            "cne5_size_latest_cross_section": style["latest_cross_section"],
            "cne5_size_cross_section_mean_percentile_1y": style["cross_section_mean_percentile_1y"],
            "cne5_size_cross_section_mean_windows": style["cross_section_mean_windows"],
            "benchmark_weighted_size": style["benchmark_weighted_mean"],
        },
        "top_small_cap_exposure": small_exposure_top[
            [
                "factor",
                "category",
                "display_name",
                "small_cap_exposure",
                "ic_mean_20",
                "ic_mean_60",
                "ic_mean_120",
                "group_top_dd_20",
                "group_top_dd_60",
                "coverage_20",
            ]
        ].to_dict("records"),
        "ranked_candidates": top[
            [
                "factor",
                "category",
                "display_name",
                "selection_score",
                "small_cap_exposure",
                "beta_exposure",
                "earnings_yield_exposure",
                "value_btop_exposure",
                "growth_exposure",
                "ic_latest",
                "ic_mean_20",
                "ic_ir_20",
                "ic_mean_60",
                "ic_ir_60",
                "ic_mean_120",
                "ic_ir_120",
                "group_top_dd_20",
                "group_top_dd_60",
                "group_top_dd_120",
                "coverage_20",
                "score_path",
                "source_path",
            ]
        ].to_dict("records"),
        "large_cap_tilted_recent_positive": anti[
            [
                "factor",
                "category",
                "display_name",
                "small_cap_exposure",
                "ic_mean_20",
                "ic_mean_60",
                "ic_mean_120",
                "coverage_20",
            ]
        ].to_dict("records"),
    }


pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
df = build_rows(pack)
df["selection_score"] = df.apply(factor_score, axis=1)

df.sort_values("selection_score", ascending=False).to_csv(OUT / "small_cap_factor_rank.csv", index=False)
summary = summarize(pack, df)
(OUT / "small_cap_evidence_summary.json").write_text(
    json.dumps(summary, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
print(json.dumps(summary, ensure_ascii=False, indent=2))
