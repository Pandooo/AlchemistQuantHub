import json
from pathlib import Path


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "AGENTS.md").exists())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-08-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-08-29.json"
OUT = Path(__file__).with_name("growth_research_summary.json")


def safe_get(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def ic_metric(summary, window, field):
    return safe_get(summary, "analysis", "ic_series", "windows", str(window), field)


def drawdown_metric(summary, window, field):
    return safe_get(summary, "analysis", "drawdown", "windows", str(window), field)


def coverage(summary, window):
    return safe_get(summary, "windows", str(window), "coverage")


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    factors = feature["factor_summaries"]

    rows = []
    for code, summary in factors.items():
        exposure = summary.get("style_exposure") or {}
        ic20 = ic_metric(summary, 20, "mean")
        ic60 = ic_metric(summary, 60, "mean")
        ic120 = ic_metric(summary, 120, "mean")
        ir20 = ic_metric(summary, 20, "ir")
        ir60 = ic_metric(summary, 60, "ir")
        ir120 = ic_metric(summary, 120, "ir")
        dd20 = drawdown_metric(summary, 20, "group_top_relative_drawdown")
        dd60 = drawdown_metric(summary, 60, "group_top_relative_drawdown")
        latest_non_null = summary.get("latest_non_null") or 0
        coverage20 = coverage(summary, 20) or 0.0
        coverage60 = coverage(summary, 60) or 0.0
        growth_exposure = exposure.get("growth")
        beta_exposure = exposure.get("beta")
        size_exposure = exposure.get("size")
        value_exposure = exposure.get("value_btop")
        ey_exposure = exposure.get("earnings_yield")

        ic_terms = [x for x in [ic20, ic60, ic120] if isinstance(x, (int, float))]
        ir_terms = [x for x in [ir20, ir60, ir120] if isinstance(x, (int, float))]
        ic_avg = sum(ic_terms) / len(ic_terms) if ic_terms else None
        ir_avg = sum(ir_terms) / len(ir_terms) if ir_terms else None
        positive_ic_windows = sum(1 for x in [ic20, ic60, ic120] if isinstance(x, (int, float)) and x > 0)
        stable_positive_ic = positive_ic_windows == 3
        category = summary.get("category")
        category_fit = 1.0 if category in {"growth", "profit", "sentiment"} else 0.5 if category in {"momentum", "other"} else 0.0
        exposure_term = growth_exposure if isinstance(growth_exposure, (int, float)) else 0.0
        ic_term = ic_avg if isinstance(ic_avg, (int, float)) else -0.05
        ir_term = 0.02 * ir_avg if isinstance(ir_avg, (int, float)) else 0.0
        coverage_penalty = 0.0 if latest_non_null >= 500 else 0.03 if latest_non_null >= 200 else 0.07
        drawdown_penalty = 0.0
        for dd in [dd20, dd60]:
            if isinstance(dd, (int, float)) and dd < -0.25:
                drawdown_penalty += 0.02
        score = exposure_term + ic_term + ir_term + 0.03 * category_fit - coverage_penalty - drawdown_penalty
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": category,
                "status": summary.get("status"),
                "latest_non_null": latest_non_null,
                "coverage_20": coverage20,
                "coverage_60": coverage60,
                "growth_exposure": growth_exposure,
                "beta_exposure": beta_exposure,
                "size_exposure": size_exposure,
                "value_btop_exposure": value_exposure,
                "earnings_yield_exposure": ey_exposure,
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "ic_avg": ic_avg,
                "positive_ic_windows": positive_ic_windows,
                "stable_positive_ic": stable_positive_ic,
                "top_relative_drawdown_20": dd20,
                "top_relative_drawdown_60": dd60,
                "score": score,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )

    by_growth_exposure = sorted(rows, key=lambda r: (r["growth_exposure"] is not None, r["growth_exposure"] or -999), reverse=True)
    by_ic = sorted(rows, key=lambda r: (r["ic_avg"] is not None, r["ic_avg"] or -999), reverse=True)
    by_composite = sorted(rows, key=lambda r: r["score"], reverse=True)
    growth_category = [r for r in rows if r["category"] == "growth"]
    profit_sentiment = [r for r in rows if r["category"] in {"profit", "sentiment"}]
    known_growth_logic = [
        r for r in rows
        if r["factor"] in {
            "CON_FORECAST_NP_3MCHG",
            "CON_FORECAST_ROE_FY1",
            "CON_FORECAST_SALES_3MCHG",
            "EPS_FY1_3MCHG",
            "NP_YOY_TTM",
            "OR_YOY_TTM",
            "OP_YOY_TTM",
            "ROE_DELTA_TTM",
            "AOG",
            "SURPRISE",
        }
    ]

    market = feature["market_state"]
    style = feature["style_state"]["styles"]["growth"]["inputs"]["growth"]
    resource_matrix = [
        {
            "name": r.get("name"),
            "role": r.get("role"),
            "metadata_md": r.get("metadata_md"),
            "max_observed_date": r.get("max_observed_date"),
        }
        for r in manifest["resources"]
        if r.get("source_type") == "matrix"
    ]
    output = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "market_snapshot": {
            "csi800_return_20": safe_get(market, "returns", "benchmark", "return_windows", "20"),
            "csi800_return_60": safe_get(market, "returns", "benchmark", "return_windows", "60"),
            "csi800_return_120": safe_get(market, "returns", "benchmark", "return_windows", "120"),
            "csi800_vol_20": safe_get(market, "returns", "benchmark", "vol_windows", "20"),
            "pe_ttm_percentile_5y": safe_get(market, "index_indicators", "pe_ttm", "percentile_5y"),
            "pb_lf_percentile_5y": safe_get(market, "index_indicators", "pb_lf", "percentile_5y"),
            "fed_spread": safe_get(market, "fed_model", "fed_spread"),
            "rf_percentile_5y": safe_get(market, "fed_model", "rf_percentile_5y"),
            "turnover_median_percentile_2y": safe_get(market, "turnover", "median_turnover_percentile_2y"),
        },
        "growth_style_snapshot": style,
        "matrix_resources": resource_matrix,
        "rankings": {
            "top_growth_exposure": by_growth_exposure[:20],
            "top_ic_avg": by_ic[:20],
            "top_composite_growth_research_score": by_composite[:25],
            "growth_category": sorted(growth_category, key=lambda r: r["score"], reverse=True)[:25],
            "profit_sentiment_growth_logic": sorted(profit_sentiment, key=lambda r: r["score"], reverse=True)[:25],
            "known_growth_logic": sorted(known_growth_logic, key=lambda r: r["score"], reverse=True),
        },
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
