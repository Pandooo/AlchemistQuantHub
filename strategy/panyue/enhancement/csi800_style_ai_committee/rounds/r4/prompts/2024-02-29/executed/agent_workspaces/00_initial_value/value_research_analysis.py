import csv
import json
import math
from pathlib import Path


def find_repo_root(path):
    for parent in [path, *path.parents]:
        if (parent / "README.md").exists() and (parent / "strategy").exists() and (parent / "factor").exists():
            return parent
    raise RuntimeError("Cannot locate AQH repo root")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-02-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-02-29.json"
OUT_DIR = Path(__file__).resolve().parent


def finite(value, default=0.0):
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return default


def window(metric, name, horizon, field, default=0.0):
    try:
        return finite(metric[name]["windows"][str(horizon)][field], default)
    except Exception:
        return default


def factor_row(code, summary):
    analysis = summary.get("analysis", {})
    ic = analysis.get("ic_series", {})
    dd = analysis.get("drawdown", {})
    exposure = summary.get("style_exposure", {})
    latest_non_null = finite(summary.get("latest_non_null"))
    n_symbols = finite(summary.get("n_symbols"))
    coverage_latest = latest_non_null / n_symbols if n_symbols else 0.0
    ic20 = window(analysis, "ic_series", 20, "mean")
    ic60 = window(analysis, "ic_series", 60, "mean")
    ic120 = window(analysis, "ic_series", 120, "mean")
    ir20 = window(analysis, "ic_series", 20, "ir")
    ir60 = window(analysis, "ic_series", 60, "ir")
    ir120 = window(analysis, "ic_series", 120, "ir")
    topdd20 = window(analysis, "drawdown", 20, "group_top_relative_drawdown")
    topdd60 = window(analysis, "drawdown", 60, "group_top_relative_drawdown")
    topdd120 = window(analysis, "drawdown", 120, "group_top_relative_drawdown")
    lsdd20 = window(analysis, "drawdown", 20, "long_short_drawdown")
    e_y = finite(exposure.get("earnings_yield"))
    btop = finite(exposure.get("value_btop"))
    beta = finite(exposure.get("beta"))
    growth = finite(exposure.get("growth"))
    size = finite(exposure.get("size"))
    value_exposure = max(e_y, btop)
    balanced_value = 0.55 * e_y + 0.45 * btop
    recent_headwind = min(ic20, 0.0)
    dd_penalty = min(topdd60, 0.0) + 0.5 * min(lsdd20, 0.0)
    defensive_bonus = max(-beta, 0.0) * 0.08
    coverage_penalty = max(0.0, 0.95 - coverage_latest) * 0.6
    score = (
        0.9 * balanced_value
        + 0.35 * ic60
        + 0.2 * ic120
        + defensive_bonus
        + 0.1 * min(growth, 0.3)
        + 0.2 * dd_penalty
        + 0.15 * recent_headwind
        - coverage_penalty
    )
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "status": summary.get("status"),
        "last_observed_date": summary.get("last_observed_date"),
        "coverage_latest": coverage_latest,
        "coverage_20": window({"x": summary.get("windows", {})}, "x", 20, "coverage"),
        "earnings_yield_exp": e_y,
        "value_btop_exp": btop,
        "balanced_value_exp": balanced_value,
        "beta_exp": beta,
        "growth_exp": growth,
        "size_exp": size,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "latest_ic": finite(ic.get("latest")),
        "ic_last_observed_date": ic.get("last_observed_date"),
        "topdd20": topdd20,
        "topdd60": topdd60,
        "topdd120": topdd120,
        "lsdd20": lsdd20,
        "score": score,
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    rows = [factor_row(code, summary) for code, summary in pack["factor_summaries"].items()]
    rows.sort(key=lambda r: r["score"], reverse=True)

    value_like = [
        r for r in rows
        if r["coverage_latest"] >= 0.75
        and r["last_observed_date"] <= pack["asof_date"]
        and (r["earnings_yield_exp"] >= 0.25 or r["value_btop_exp"] >= 0.25)
    ]
    value_category = [r for r in rows if r["category"] == "value"]
    rejected_signals = [
        r for r in value_like
        if r["ic20_mean"] < -0.12 or r["topdd60"] < -0.18 or r["coverage_latest"] < 0.9
    ]

    market = pack["market_state"]
    style_value = pack["style_state"]["styles"]["value"]["inputs"]
    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "feature_pack_hash": pack["feature_pack_hash"],
        "resource_manifest_hash_in_file": manifest.get("resource_manifest_hash"),
        "resource_manifest_feature_pack_hash": manifest.get("feature_pack_hash"),
        "factor_count": len(rows),
        "value_category_count": len(value_category),
        "value_like_count": len(value_like),
        "market_snapshot": {
            "fed_spread": market["fed_model"].get("fed_spread"),
            "equity_earnings_yield": market["fed_model"].get("equity_earnings_yield"),
            "rf_latest_decimal": market["fed_model"].get("rf_latest_decimal"),
            "rf_percentile_5y": market["fed_model"].get("rf_percentile_5y"),
            "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"].get("percentile_5y"),
            "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"].get("percentile_5y"),
            "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"].get("percentile_5y"),
            "turnover_median_percentile_2y": market["turnover"].get("median_turnover_percentile_2y"),
            "benchmark_return_20": market["returns"]["benchmark"]["return_windows"].get("20"),
            "benchmark_return_60": market["returns"]["benchmark"]["return_windows"].get("60"),
            "benchmark_return_120": market["returns"]["benchmark"]["return_windows"].get("120"),
        },
        "style_value_snapshot": {
            "earnings_yield_cross_section_percentile_1y": style_value["earnings_yield"].get("cross_section_mean_percentile_1y"),
            "earnings_yield_latest_mean": style_value["earnings_yield"]["latest_cross_section"].get("mean"),
            "earnings_yield_benchmark_weighted_mean": style_value["earnings_yield"].get("benchmark_weighted_mean"),
            "btop_cross_section_percentile_1y": style_value["value_btop"].get("cross_section_mean_percentile_1y"),
            "btop_latest_mean": style_value["value_btop"]["latest_cross_section"].get("mean"),
            "btop_benchmark_weighted_mean": style_value["value_btop"].get("benchmark_weighted_mean"),
        },
        "top_value_like": value_like[:25],
        "top_value_category": sorted(value_category, key=lambda r: r["score"], reverse=True)[:30],
        "rejected_signals": sorted(rejected_signals, key=lambda r: (r["topdd60"], r["ic20_mean"]))[:20],
        "matrix_resources": [
            {
                "name": r.get("name"),
                "role": r.get("role"),
                "metadata_md": r.get("metadata_md"),
                "max_observed_date": r.get("max_observed_date"),
            }
            for r in manifest["resources"]
            if r.get("source_type") == "matrix"
        ],
    }

    (OUT_DIR / "value_research_metrics.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    with (OUT_DIR / "value_factor_screen.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({
        "output_json": str(OUT_DIR / "value_research_metrics.json"),
        "output_csv": str(OUT_DIR / "value_factor_screen.csv"),
        "top_value_like": [r["factor"] for r in value_like[:10]],
        "top_value_category": [r["factor"] for r in sorted(value_category, key=lambda x: x["score"], reverse=True)[:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
