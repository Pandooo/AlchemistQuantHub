import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-02-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-02-29.json"
OUT = Path(__file__).resolve().parent / "small_cap_screen.json"


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    factors = feature["factor_summaries"]

    manifest_by_name = {
        item["name"]: item for item in manifest.get("resources", []) if isinstance(item, dict) and "name" in item
    }

    rows = []
    for code, info in factors.items():
        if info.get("status") != "ok":
            continue
        exposure = info.get("style_exposure") or {}
        analysis = info.get("analysis") or {}
        ic = (analysis.get("ic_series") or {}).get("windows") or {}
        dd = (analysis.get("drawdown") or {}).get("windows") or {}
        windows = info.get("windows") or {}
        row = {
            "factor": code,
            "display_name": info.get("display_name"),
            "category": info.get("category"),
            "source_path": info.get("source_path"),
            "score_path": info.get("score_path"),
            "resource": manifest_by_name.get(code, {}),
            "last_observed_date": info.get("last_observed_date"),
            "latest_non_null": info.get("latest_non_null"),
            "coverage_20": get(windows, ["20", "coverage"]),
            "coverage_60": get(windows, ["60", "coverage"]),
            "coverage_120": get(windows, ["120", "coverage"]),
            "size_exposure": exposure.get("size"),
            "beta_exposure": exposure.get("beta"),
            "growth_exposure": exposure.get("growth"),
            "value_btop_exposure": exposure.get("value_btop"),
            "earnings_yield_exposure": exposure.get("earnings_yield"),
            "ic_latest": (analysis.get("ic_series") or {}).get("latest"),
            "ic_mean_20": get(ic, ["20", "mean"]),
            "ic_ir_20": get(ic, ["20", "ir"]),
            "ic_mean_60": get(ic, ["60", "mean"]),
            "ic_ir_60": get(ic, ["60", "ir"]),
            "ic_mean_120": get(ic, ["120", "mean"]),
            "ic_ir_120": get(ic, ["120", "ir"]),
            "top_relative_drawdown_120": get(dd, ["120", "group_top_relative_drawdown"]),
            "long_short_drawdown_120": get(dd, ["120", "long_short_drawdown"]),
        }
        # Small-cap expression plus PIT analysis quality. Keep the scoring simple and auditable.
        size_term = max(0.0, -(row["size_exposure"] or 0.0))
        ic20 = row["ic_mean_20"] or 0.0
        ic60 = row["ic_mean_60"] or 0.0
        ic120 = row["ic_mean_120"] or 0.0
        dd_penalty = abs(min(0.0, row["top_relative_drawdown_120"] or 0.0))
        cov = min([x for x in [row["coverage_20"], row["coverage_60"], row["coverage_120"]] if x is not None] or [0.0])
        row["small_cap_fit_score"] = (
            2.0 * size_term
            + 1.2 * ic20
            + 0.8 * ic60
            + 0.4 * ic120
            + 0.4 * cov
            - 0.8 * dd_penalty
        )
        rows.append(row)

    small = [r for r in rows if (r["size_exposure"] is not None and r["size_exposure"] <= -0.15)]
    small_sorted = sorted(small, key=lambda r: r["small_cap_fit_score"], reverse=True)
    negative_size_sorted = sorted(
        [r for r in rows if r["size_exposure"] is not None],
        key=lambda r: r["size_exposure"],
    )

    market = feature["market_state"]
    style = feature["style_state"]["styles"]["small_cap"]["inputs"]["size"]
    result = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "market_extract": {
            "benchmark_return_20": get(market, ["returns", "benchmark", "return_windows", "20"]),
            "benchmark_return_60": get(market, ["returns", "benchmark", "return_windows", "60"]),
            "benchmark_return_120": get(market, ["returns", "benchmark", "return_windows", "120"]),
            "benchmark_vol_20": get(market, ["returns", "benchmark", "vol_windows", "20"]),
            "turnover_median_latest": get(market, ["turnover", "latest_cross_section", "median"]),
            "turnover_median_percentile_2y": get(market, ["turnover", "median_turnover_percentile_2y"]),
            "fed_spread": get(market, ["fed_model", "fed_spread"]),
            "rf_percentile_5y": get(market, ["fed_model", "rf_percentile_5y"]),
            "pe_ttm_percentile_5y": get(market, ["index_indicators", "pe_ttm", "percentile_5y"]),
            "pb_lf_percentile_5y": get(market, ["index_indicators", "pb_lf", "percentile_5y"]),
            "dividend_yield_percentile_5y": get(market, ["index_indicators", "dividend_yield_ttm", "percentile_5y"]),
        },
        "small_cap_style_extract": {
            "size_cross_section_mean": style.get("latest_cross_section", {}).get("mean"),
            "size_cross_section_median": style.get("latest_cross_section", {}).get("median"),
            "size_benchmark_weighted_mean": style.get("benchmark_weighted_mean"),
            "size_mean_percentile_1y": style.get("cross_section_mean_percentile_1y"),
            "size_mean_20": get(style, ["cross_section_mean_windows", "20", "mean"]),
            "size_mean_60": get(style, ["cross_section_mean_windows", "60", "mean"]),
            "size_mean_120": get(style, ["cross_section_mean_windows", "120", "mean"]),
        },
        "top_small_cap_fit": small_sorted[:30],
        "most_negative_size_exposure": negative_size_sorted[:30],
        "selected_inspection": {
            code: factors.get(code)
            for code in [
                "SM_MKT_CAP",
                "MKT_CAP",
                "MIN_AMOUNT_5D",
                "AMOUNT_1M",
                "AMOUNT_MONTHEND",
                "TURNOVER_1M",
                "MAX_TURN5DRANK_OVER20D",
                "REVERSE_1M",
                "REVERSE_2M",
                "STD_1M",
                "VOL_1Y_STD",
                "QUALITY_SCORE",
                "VALUE_BLEND",
                "ABCM_V3_LONG",
                "ABCM_V3_SHORT",
            ]
            if code in factors
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"written": str(OUT), "top": small_sorted[:8]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
