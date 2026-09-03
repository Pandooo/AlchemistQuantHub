import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUT = Path(__file__).with_name("value_initial_analysis.json")


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def pick(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def round_float(value, digits=6):
    if finite(value):
        return round(float(value), digits)
    return None


def factor_row(code, summary):
    ic = pick(summary, "analysis", "ic_series", "windows", default={}) or {}
    dd = pick(summary, "analysis", "drawdown", "windows", default={}) or {}
    exposure = summary.get("style_exposure") or {}
    vb = exposure.get("value_btop")
    ey = exposure.get("earnings_yield")
    growth = exposure.get("growth")
    beta = exposure.get("beta")
    size = exposure.get("size")
    value_parts = [x for x in [vb, ey] if finite(x)]
    value_exposure = sum(value_parts) / len(value_parts) if value_parts else None
    ic_means = {w: pick(ic, w, "mean") for w in ["20", "60", "120"]}
    ic_latest = pick(summary, "analysis", "ic_series", "latest")
    ic_score = None
    if all(finite(ic_means[w]) for w in ["20", "60", "120"]):
        ic_score = 0.50 * ic_means["20"] + 0.30 * ic_means["60"] + 0.20 * ic_means["120"]
    positive_windows = sum(1 for v in list(ic_means.values()) + [ic_latest] if finite(v) and v > 0)
    coverage20 = pick(summary, "windows", "20", "coverage")
    top_dd20 = pick(dd, "20", "group_top_relative_drawdown")
    ls_dd20 = pick(dd, "20", "long_short_drawdown")
    latest_non_null = summary.get("latest_non_null")
    last_observed = summary.get("last_observed_date")
    purity = None
    if finite(value_exposure):
        purity = value_exposure - 0.15 * abs(growth or 0) - 0.08 * abs(size or 0)
    rank_score = None
    if finite(purity) and finite(ic_score) and finite(coverage20):
        drawdown_penalty = abs(top_dd20) if finite(top_dd20) else 0.2
        stale_penalty = 0.04 if last_observed and last_observed < "2024-10-30" else 0.0
        coverage_penalty = max(0.0, 0.98 - coverage20)
        rank_score = purity + 2.0 * ic_score + 0.10 * positive_windows - 0.30 * drawdown_penalty - stale_penalty - coverage_penalty
    source_path = summary.get("source_path")
    withdrawn_path = ROOT / source_path.rsplit("/", 1)[0] / "WITHDRAWN.md" if source_path else None
    withdrawn = bool(withdrawn_path and withdrawn_path.exists())
    return {
        "factor": code,
        "category": summary.get("category"),
        "display_name": summary.get("display_name"),
        "last_observed_date": last_observed,
        "coverage20": round_float(coverage20),
        "latest_non_null": latest_non_null,
        "style_value_btop": round_float(vb),
        "style_earnings_yield": round_float(ey),
        "style_growth": round_float(growth),
        "style_beta": round_float(beta),
        "style_size": round_float(size),
        "value_exposure": round_float(value_exposure),
        "purity_score": round_float(purity),
        "ic_latest": round_float(ic_latest),
        "ic20_mean": round_float(ic_means.get("20")),
        "ic60_mean": round_float(ic_means.get("60")),
        "ic120_mean": round_float(ic_means.get("120")),
        "ic_score": round_float(ic_score),
        "positive_ic_fields": positive_windows,
        "top_relative_dd20": round_float(top_dd20),
        "long_short_dd20": round_float(ls_dd20),
        "rank_score": round_float(rank_score),
        "score_path": summary.get("score_path"),
        "source_path": source_path,
        "withdrawn": withdrawn,
        "withdrawn_marker": str(withdrawn_path.relative_to(ROOT)) if withdrawn else None,
    }


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())
    factors = [factor_row(code, s) for code, s in fp["factor_summaries"].items()]
    value_like = [
        row for row in factors
        if row["category"] in {"value", "profit", "other"}
        and finite(row["value_exposure"])
        and row["value_exposure"] > 0.25
        and row["coverage20"] is not None
        and row["coverage20"] >= 0.90
    ]
    for rows in [factors, value_like]:
        rows.sort(key=lambda r: (r["rank_score"] if r["rank_score"] is not None else -999), reverse=True)

    market = fp["market_state"]
    style_value = fp["style_state"]["styles"]["value"]["inputs"]
    result = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "market_snapshot": {
            "fed_spread": round_float(pick(market, "fed_model", "fed_spread")),
            "equity_earnings_yield": round_float(pick(market, "fed_model", "equity_earnings_yield")),
            "rf_latest": round_float(pick(market, "fed_model", "rf_latest")),
            "rf_percentile_5y": round_float(pick(market, "fed_model", "rf_percentile_5y")),
            "index_dividend_yield": round_float(pick(market, "index_indicators", "dividend_yield_ttm", "latest")),
            "index_dividend_yield_percentile_5y": round_float(pick(market, "index_indicators", "dividend_yield_ttm", "percentile_5y")),
            "pb_lf_percentile_5y": round_float(pick(market, "index_indicators", "pb_lf", "percentile_5y")),
            "pb_ttm_percentile_5y": round_float(pick(market, "index_indicators", "pb_ttm", "percentile_5y")),
            "pe_ttm_percentile_5y": round_float(pick(market, "index_indicators", "pe_ttm", "percentile_5y")),
            "total_market_value_percentile_5y": round_float(pick(market, "index_indicators", "total_market_value", "percentile_5y")),
            "benchmark_return_20d": round_float(pick(market, "returns", "benchmark", "return_windows", "20")),
            "benchmark_return_60d": round_float(pick(market, "returns", "benchmark", "return_windows", "60")),
            "benchmark_vol_20d": round_float(pick(market, "returns", "benchmark", "vol_windows", "20")),
            "turnover_median_percentile_2y": round_float(pick(market, "turnover", "median_turnover_percentile_2y")),
        },
        "style_value_snapshot": {
            "value_btop_mean": round_float(pick(style_value, "value_btop", "latest_cross_section", "mean")),
            "value_btop_mean_percentile_1y": round_float(pick(style_value, "value_btop", "cross_section_mean_percentile_1y")),
            "value_btop_mean_20d": round_float(pick(style_value, "value_btop", "cross_section_mean_windows", "20", "mean")),
            "value_btop_mean_60d": round_float(pick(style_value, "value_btop", "cross_section_mean_windows", "60", "mean")),
            "value_btop_mean_120d": round_float(pick(style_value, "value_btop", "cross_section_mean_windows", "120", "mean")),
            "earnings_yield_mean": round_float(pick(style_value, "earnings_yield", "latest_cross_section", "mean")),
            "earnings_yield_mean_percentile_1y": round_float(pick(style_value, "earnings_yield", "cross_section_mean_percentile_1y")),
            "earnings_yield_mean_20d": round_float(pick(style_value, "earnings_yield", "cross_section_mean_windows", "20", "mean")),
            "earnings_yield_mean_60d": round_float(pick(style_value, "earnings_yield", "cross_section_mean_windows", "60", "mean")),
            "earnings_yield_mean_120d": round_float(pick(style_value, "earnings_yield", "cross_section_mean_windows", "120", "mean")),
        },
        "top_value_like_ranked": value_like[:25],
        "top_eligible_value_like_ranked": [r for r in value_like if not r["withdrawn"]][:25],
        "top_value_category_ranked": [r for r in factors if r["category"] == "value"][:30],
        "withdrawn_value_resources_in_pack": [
            r for r in factors
            if r["category"] == "value" and r["withdrawn"]
        ],
        "negative_or_avoid_value_factors": [
            r for r in factors
            if r["category"] == "value"
            and (
                not finite(r["coverage20"])
                or r["coverage20"] < 0.90
                or not finite(r["value_exposure"])
                or r["value_exposure"] < 0.10
                or (finite(r["ic_score"]) and r["ic_score"] < -0.04)
            )
        ][:20],
        "resource_counts": {
            "manifest_resources": len(rm["resources"]),
            "factor_summaries": len(fp["factor_summaries"]),
            "available_score_count": pick(fp, "factor_pool", "available_score_count"),
            "analysis_ic_missing_count": pick(fp, "factor_pool", "analysis_ic_missing_count"),
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
