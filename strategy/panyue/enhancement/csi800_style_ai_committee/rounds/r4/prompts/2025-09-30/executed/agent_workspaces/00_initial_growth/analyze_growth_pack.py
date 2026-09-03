#!/usr/bin/env python3
"""Summarize PIT-safe feature-pack evidence for the growth researcher."""

from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-09-30.json"
OUT = Path(__file__).with_name("growth_feature_pack_summary.json")


def num(value, default=None):
    if value is None:
        return default
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(value) or math.isinf(value):
        return default
    return value


def get_window(summary, block, window, field):
    return num(summary.get("analysis", {}).get(block, {}).get("windows", {}).get(window, {}).get(field))


def summarize_factor(code, summary):
    style = summary.get("style_exposure") or {}
    windows = summary.get("windows") or {}
    latest_non_null = num(summary.get("latest_non_null"), 0)
    n_symbols = num(summary.get("n_symbols"), 0)
    coverage_latest = latest_non_null / n_symbols if n_symbols else None
    row = {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "status": summary.get("status"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": latest_non_null,
        "coverage_latest": coverage_latest,
        "coverage_20": num(windows.get("20", {}).get("coverage")),
        "ic20_mean_20": get_window(summary, "ic_series", "20", "mean"),
        "ic20_ir_20": get_window(summary, "ic_series", "20", "ir"),
        "ic20_mean_60": get_window(summary, "ic_series", "60", "mean"),
        "ic20_ir_60": get_window(summary, "ic_series", "60", "ir"),
        "ic20_mean_120": get_window(summary, "ic_series", "120", "mean"),
        "ic20_ir_120": get_window(summary, "ic_series", "120", "ir"),
        "ic20_latest": num(summary.get("analysis", {}).get("ic_series", {}).get("latest")),
        "top_rel_dd_20": get_window(summary, "drawdown", "20", "group_top_relative_drawdown"),
        "top_rel_dd_60": get_window(summary, "drawdown", "60", "group_top_relative_drawdown"),
        "top_rel_dd_120": get_window(summary, "drawdown", "120", "group_top_relative_drawdown"),
        "ls_dd_20": get_window(summary, "drawdown", "20", "long_short_drawdown"),
        "style_growth": num(style.get("growth"), 0.0),
        "style_size": num(style.get("size"), 0.0),
        "style_beta": num(style.get("beta"), 0.0),
        "style_earnings_yield": num(style.get("earnings_yield"), 0.0),
        "style_value_btop": num(style.get("value_btop"), 0.0),
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }
    recent = row["ic20_mean_20"] or 0.0
    medium = row["ic20_mean_60"] or 0.0
    long = row["ic20_mean_120"] or 0.0
    growth_exp = row["style_growth"] or 0.0
    coverage = row["coverage_latest"] or 0.0
    dd_penalty = abs(row["top_rel_dd_60"] or 0.0)
    stale_penalty = 0.05 if row["last_observed_date"] != "2025-09-29" else 0.0
    category_bonus = 0.03 if row["category"] == "growth" else 0.0
    row["growth_research_score"] = (
        0.35 * medium
        + 0.25 * recent
        + 0.20 * long
        + 0.15 * growth_exp
        + 0.03 * coverage
        + category_bonus
        - 0.08 * dd_penalty
        - stale_penalty
    )
    return row


def top(rows, key, n=15, reverse=True, predicate=None):
    filtered = [r for r in rows if predicate(r)] if predicate else list(rows)
    return sorted(filtered, key=lambda r: (r.get(key) is not None, r.get(key) or -999), reverse=reverse)[:n]


def main():
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = [summarize_factor(code, summary) for code, summary in pack["factor_summaries"].items()]
    ok_rows = [r for r in rows if r["status"] == "ok"]
    growth_rows = [r for r in ok_rows if r["category"] == "growth"]
    stale = [r for r in rows if r["last_observed_date"] != "2025-09-29"]

    style_growth = pack["style_state"]["styles"]["growth"]["inputs"]["growth"]
    market = pack["market_state"]
    out = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "resource_counts": {
            "feature_factors": len(pack["factor_summaries"]),
            "manifest_resources": len(manifest["resources"]),
            "ok_factors": len(ok_rows),
            "growth_factors": len(growth_rows),
            "stale_factors": len(stale),
        },
        "style_growth_state": {
            "cross_section_mean_percentile_1y": style_growth["cross_section_mean_percentile_1y"],
            "latest_mean": style_growth["latest_cross_section"]["mean"],
            "latest_median": style_growth["latest_cross_section"]["median"],
            "benchmark_weighted_mean": style_growth["benchmark_weighted_mean"],
            "window_20_mean": style_growth["cross_section_mean_windows"]["20"]["mean"],
            "window_60_mean": style_growth["cross_section_mean_windows"]["60"]["mean"],
            "window_120_mean": style_growth["cross_section_mean_windows"]["120"]["mean"],
        },
        "market_state_selected": {
            "benchmark_returns": market["returns"]["benchmark"]["return_windows"],
            "benchmark_vol": market["returns"]["benchmark"]["vol_windows"],
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"]["percentile_5y"],
            "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"]["percentile_5y"],
            "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
            "fed_spread": market["fed_model"]["fed_spread"],
            "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
            "turnover_median_percentile_2y": market["turnover"]["median_turnover_percentile_2y"],
            "turnover_latest_median": market["turnover"]["latest_cross_section"]["median"],
            "top_industry_returns_20": market["industry"]["top_industry_returns"]["20"][:6],
            "top_industry_returns_60": market["industry"]["top_industry_returns"]["60"][:6],
        },
        "top_growth_by_research_score": top(
            growth_rows,
            "growth_research_score",
            20,
            predicate=lambda r: (r["coverage_latest"] or 0) >= 0.90 and r["last_observed_date"] == "2025-09-29",
        ),
        "top_growth_by_60d_ic": top(
            growth_rows,
            "ic20_mean_60",
            20,
            predicate=lambda r: (r["coverage_latest"] or 0) >= 0.90,
        ),
        "top_all_by_growth_exposure": top(
            ok_rows,
            "style_growth",
            20,
            predicate=lambda r: (r["coverage_latest"] or 0) >= 0.90,
        ),
        "top_all_by_60d_ic": top(
            ok_rows,
            "ic20_mean_60",
            20,
            predicate=lambda r: (r["coverage_latest"] or 0) >= 0.90 and r["last_observed_date"] == "2025-09-29",
        ),
        "watchlist": {
            code: next((r for r in rows if r["factor"] == code), None)
            for code in [
                "ROE_TTM_YOY",
                "NP_TTM_YOY",
                "OP_TTM_YOY",
                "FORECAST_NP_YOY_FY1",
                "FORECAST_NP_YOY_FY2",
                "CON_FORECAST_NP_3MCHG",
                "SUE",
                "SUR",
                "UEPERC",
                "EPS_ACCELERATION",
                "NP_Q_YOY_STB_2Y",
                "OP_Q_YOY_STB_2Y",
                "RECON_DELTA_ROE",
                "ROE_PROTECTOR",
                "SINGLE_QTR_ROE_YOY_RATE",
            ]
        },
        "stale_or_noncurrent_factors": sorted(stale, key=lambda r: (r["category"], r["factor"])),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
