#!/usr/bin/env python3
"""Large-cap researcher diagnostics for one AI-committee feature pack.

The script reads only PIT feature-pack artifacts and writes derived rankings
inside the prompt workspace. It does not read post-asof returns or run a
portfolio backtest.
"""

from __future__ import annotations

import json
import math
from pathlib import Path


ASOF_DATE = "2025-02-27"
ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-02-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-02-28.json"
OUT = Path(__file__).resolve().parent / "large_cap_analysis.json"


def nz(value, default=0.0):
    if value is None:
        return default
    try:
        if math.isnan(value):
            return default
    except TypeError:
        pass
    return value


def get_window(summary, section, window, metric, default=0.0):
    try:
        return nz(summary["analysis"][section]["windows"][str(window)][metric], default)
    except KeyError:
        return default


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    factors = []
    for code, summary in fp["factor_summaries"].items():
        sx = summary.get("style_exposure") or {}
        ic = summary.get("analysis", {}).get("ic_series", {})
        dd = summary.get("analysis", {}).get("drawdown", {})
        windows = summary.get("windows", {})
        stale = summary.get("last_observed_date") != ASOF_DATE
        coverage_20 = nz(windows.get("20", {}).get("coverage"))
        coverage_60 = nz(windows.get("60", {}).get("coverage"))
        coverage_120 = nz(windows.get("120", {}).get("coverage"))
        ic20 = get_window(summary, "ic_series", 20, "mean")
        ic60 = get_window(summary, "ic_series", 60, "mean")
        ic120 = get_window(summary, "ic_series", 120, "mean")
        ir20 = get_window(summary, "ic_series", 20, "ir")
        ir60 = get_window(summary, "ic_series", 60, "ir")
        ir120 = get_window(summary, "ic_series", 120, "ir")
        top_dd20 = nz(dd.get("windows", {}).get("20", {}).get("group_top_relative_drawdown"))
        top_dd60 = nz(dd.get("windows", {}).get("60", {}).get("group_top_relative_drawdown"))
        long_short_dd120 = nz(dd.get("windows", {}).get("120", {}).get("long_short_drawdown"))
        size_exp = nz(sx.get("size"))
        beta_exp = nz(sx.get("beta"))
        value_exp = nz(sx.get("value_btop"))
        ey_exp = nz(sx.get("earnings_yield"))
        growth_exp = nz(sx.get("growth"))

        # A simple screening score for research triage, not an optimizer.
        quality_bonus = 0.0
        if summary.get("category") in {"profit", "value"}:
            quality_bonus += 0.10
        if beta_exp < 0.25:
            quality_bonus += 0.05
        if value_exp > 0 or ey_exp > 0:
            quality_bonus += 0.05
        score = (
            1.00 * size_exp
            + 0.90 * ic20
            + 0.55 * ic60
            + 0.35 * ic120
            + 0.20 * ir20
            + 0.10 * ir60
            + quality_bonus
            - 0.60 * max(0.0, 0.97 - coverage_20)
            - 0.35 * max(0.0, -top_dd20 - 0.08)
            - (0.40 if stale else 0.0)
        )
        factors.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "last_observed_date": summary.get("last_observed_date"),
                "latest_non_null": summary.get("latest_non_null"),
                "coverage_20": coverage_20,
                "coverage_60": coverage_60,
                "coverage_120": coverage_120,
                "size_exposure": size_exp,
                "beta_exposure": beta_exp,
                "value_btop_exposure": value_exp,
                "earnings_yield_exposure": ey_exp,
                "growth_exposure": growth_exp,
                "ic_latest": ic.get("latest"),
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "top_relative_drawdown_20": top_dd20,
                "top_relative_drawdown_60": top_dd60,
                "long_short_drawdown_120": long_short_dd120,
                "triage_score": score,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
                "analysis_dir": summary.get("analysis", {}).get("analysis_dir"),
            }
        )

    size_positive = [f for f in factors if f["size_exposure"] > 0.15 and f["coverage_20"] >= 0.97 and f["last_observed_date"] == ASOF_DATE]
    size_positive_ranked = sorted(size_positive, key=lambda x: x["triage_score"], reverse=True)
    pure_size = sorted(
        [f for f in factors if f["category"] == "size"],
        key=lambda x: (x["size_exposure"], x["ic20_mean"], x["ic60_mean"]),
        reverse=True,
    )
    quality_large = sorted(
        [f for f in size_positive if f["category"] in {"profit", "value"}],
        key=lambda x: x["triage_score"],
        reverse=True,
    )
    rejected_liquidity = sorted(
        [f for f in factors if f["category"] == "liquidity"],
        key=lambda x: x["size_exposure"],
    )[:8]
    stale_or_sparse = sorted(
        [f for f in factors if f["last_observed_date"] != ASOF_DATE or f["coverage_20"] < 0.50],
        key=lambda x: (x["last_observed_date"] or "", x["coverage_20"]),
    )

    market_state = fp["market_state"]
    style_size = fp["style_state"]["styles"]["large_cap"]["inputs"]["size"]
    resources_by_type = {}
    for item in manifest["resources"]:
        resources_by_type[item["source_type"]] = resources_by_type.get(item["source_type"], 0) + 1

    result = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "resources_by_type": resources_by_type,
        "style_size_state": {
            "benchmark_weighted_mean": style_size.get("benchmark_weighted_mean"),
            "cross_section_mean_percentile_1y": style_size.get("cross_section_mean_percentile_1y"),
            "latest_mean": style_size.get("latest_cross_section", {}).get("mean"),
            "latest_median": style_size.get("latest_cross_section", {}).get("median"),
            "window_20_mean": style_size.get("cross_section_mean_windows", {}).get("20", {}).get("mean"),
            "window_60_mean": style_size.get("cross_section_mean_windows", {}).get("60", {}).get("mean"),
            "window_120_mean": style_size.get("cross_section_mean_windows", {}).get("120", {}).get("mean"),
        },
        "market_state": {
            "benchmark_return_20": market_state["returns"]["benchmark"]["return_windows"]["20"],
            "benchmark_return_60": market_state["returns"]["benchmark"]["return_windows"]["60"],
            "benchmark_return_120": market_state["returns"]["benchmark"]["return_windows"]["120"],
            "benchmark_vol_20": market_state["returns"]["benchmark"]["vol_windows"]["20"],
            "benchmark_vol_60": market_state["returns"]["benchmark"]["vol_windows"]["60"],
            "benchmark_vol_120": market_state["returns"]["benchmark"]["vol_windows"]["120"],
            "turnover_median_percentile_2y": market_state["turnover"]["median_turnover_percentile_2y"],
            "turnover_median_latest": market_state["turnover"]["latest_cross_section"]["median"],
            "fed_spread": market_state["fed_model"]["fed_spread"],
            "rf_percentile_5y": market_state["fed_model"]["rf_percentile_5y"],
            "dividend_yield_percentile_5y": market_state["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
            "pe_ttm_percentile_5y": market_state["index_indicators"]["pe_ttm"]["percentile_5y"],
            "pb_lf_percentile_5y": market_state["index_indicators"]["pb_lf"]["percentile_5y"],
            "total_market_value_percentile_5y": market_state["index_indicators"]["total_market_value"]["percentile_5y"],
        },
        "top_size_positive": size_positive_ranked[:25],
        "pure_size_factors": pure_size,
        "quality_large_candidates": quality_large[:25],
        "liquidity_factors_low_or_negative_size": rejected_liquidity,
        "stale_or_sparse_factors": stale_or_sparse,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
