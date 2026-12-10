import csv
import json
from pathlib import Path


ROOT = next(
    p for p in Path(__file__).resolve().parents
    if (p / "README.md").exists() and (p / "quant_core").exists() and (p / ".data").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-01-31.json"
OUT_DIR = Path(__file__).resolve().parent


def get_nested(obj, path, default=None):
    cur = obj
    for key in path:
        if cur is None or key not in cur:
            return default
        cur = cur[key]
    return cur


def finite(value):
    return isinstance(value, (int, float)) and value == value


def round_float(value, ndigits=6):
    if finite(value):
        return round(value, ndigits)
    return None


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    pack = json.load(f)
with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
    manifest = json.load(f)

rows = []
for code, item in pack["factor_summaries"].items():
    analysis = item.get("analysis", {})
    ic = analysis.get("ic_series", {})
    dd = analysis.get("drawdown", {})
    row = {
        "factor": code,
        "category": item.get("category"),
        "display_name": item.get("display_name"),
        "status": item.get("status"),
        "latest_non_null": item.get("latest_non_null"),
        "n_symbols": item.get("n_symbols"),
        "coverage_20": get_nested(item, ["windows", "20", "coverage"]),
        "coverage_60": get_nested(item, ["windows", "60", "coverage"]),
        "coverage_120": get_nested(item, ["windows", "120", "coverage"]),
        "value_btop_exp": get_nested(item, ["style_exposure", "value_btop"]),
        "earnings_yield_exp": get_nested(item, ["style_exposure", "earnings_yield"]),
        "growth_exp": get_nested(item, ["style_exposure", "growth"]),
        "size_exp": get_nested(item, ["style_exposure", "size"]),
        "beta_exp": get_nested(item, ["style_exposure", "beta"]),
        "ic_latest": ic.get("latest"),
        "ic_mean_20": get_nested(ic, ["windows", "20", "mean"]),
        "ic_ir_20": get_nested(ic, ["windows", "20", "ir"]),
        "ic_mean_60": get_nested(ic, ["windows", "60", "mean"]),
        "ic_ir_60": get_nested(ic, ["windows", "60", "ir"]),
        "ic_mean_120": get_nested(ic, ["windows", "120", "mean"]),
        "ic_ir_120": get_nested(ic, ["windows", "120", "ir"]),
        "top_dd_20": get_nested(dd, ["windows", "20", "group_top_relative_drawdown"]),
        "top_dd_60": get_nested(dd, ["windows", "60", "group_top_relative_drawdown"]),
        "top_dd_120": get_nested(dd, ["windows", "120", "group_top_relative_drawdown"]),
        "ls_dd_20": get_nested(dd, ["windows", "20", "long_short_drawdown"]),
        "ls_dd_60": get_nested(dd, ["windows", "60", "long_short_drawdown"]),
        "ls_dd_120": get_nested(dd, ["windows", "120", "long_short_drawdown"]),
        "score_path": item.get("score_path"),
        "source_path": item.get("source_path"),
    }

    coverage = row["coverage_20"] or row["coverage_60"] or 0.0
    value_exp = row["value_btop_exp"] if finite(row["value_btop_exp"]) else -2.0
    ey_exp = row["earnings_yield_exp"] if finite(row["earnings_yield_exp"]) else -2.0
    beta_abs = abs(row["beta_exp"]) if finite(row["beta_exp"]) else 1.0
    growth_pos = max(row["growth_exp"], 0.0) if finite(row["growth_exp"]) else 0.0
    ic20 = row["ic_mean_20"] if finite(row["ic_mean_20"]) else 0.0
    ic60 = row["ic_mean_60"] if finite(row["ic_mean_60"]) else 0.0
    top_dd20 = row["top_dd_20"] if finite(row["top_dd_20"]) else -1.0
    row["value_research_score"] = (
        0.55 * value_exp
        + 0.35 * ey_exp
        + 0.25 * coverage
        + 0.15 * ic60
        + 0.10 * ic20
        + 0.08 * top_dd20
        - 0.08 * beta_abs
        - 0.08 * growth_pos
    )
    rows.append(row)

value_rows = [r for r in rows if r["category"] == "value"]
value_or_quality_rows = [
    r for r in rows
    if r["category"] in {"value", "profit"}
    and (finite(r["value_btop_exp"]) and r["value_btop_exp"] > 0.15 or finite(r["earnings_yield_exp"]) and r["earnings_yield_exp"] > 0.15)
    and (r["coverage_20"] or 0) > 0.7
]

def public_row(row):
    keys = [
        "factor", "category", "display_name", "latest_non_null", "coverage_20",
        "value_btop_exp", "earnings_yield_exp", "growth_exp", "size_exp", "beta_exp",
        "ic_latest", "ic_mean_20", "ic_ir_20", "ic_mean_60", "ic_ir_60", "ic_mean_120",
        "top_dd_20", "top_dd_60", "top_dd_120", "value_research_score",
        "score_path", "source_path",
    ]
    return {k: round_float(row[k]) if isinstance(row.get(k), float) else row.get(k) for k in keys}

outputs = {
    "asof_date": pack["asof_date"],
    "rebalance_date": pack["rebalance_date"],
    "market_snapshot": {
        "fed_spread": pack["market_state"]["fed_model"].get("fed_spread"),
        "rf_latest_decimal": pack["market_state"]["fed_model"].get("rf_latest_decimal"),
        "equity_earnings_yield": pack["market_state"]["fed_model"].get("equity_earnings_yield"),
        "dividend_yield_ttm": pack["market_state"]["index_indicators"]["dividend_yield_ttm"].get("latest"),
        "dividend_yield_percentile_5y": pack["market_state"]["index_indicators"]["dividend_yield_ttm"].get("percentile_5y"),
        "pb_lf": pack["market_state"]["index_indicators"]["pb_lf"].get("latest"),
        "pb_lf_percentile_5y": pack["market_state"]["index_indicators"]["pb_lf"].get("percentile_5y"),
        "pb_ttm": pack["market_state"]["index_indicators"]["pb_ttm"].get("latest"),
        "pb_ttm_percentile_5y": pack["market_state"]["index_indicators"]["pb_ttm"].get("percentile_5y"),
        "pe_ttm": pack["market_state"]["index_indicators"]["pe_ttm"].get("latest"),
        "pe_ttm_percentile_5y": pack["market_state"]["index_indicators"]["pe_ttm"].get("percentile_5y"),
        "benchmark_return_20": pack["market_state"]["returns"]["benchmark"]["return_windows"].get("20"),
        "benchmark_return_60": pack["market_state"]["returns"]["benchmark"]["return_windows"].get("60"),
        "benchmark_return_120": pack["market_state"]["returns"]["benchmark"]["return_windows"].get("120"),
        "turnover_median_percentile_2y": pack["market_state"]["turnover"].get("median_turnover_percentile_2y"),
    },
    "value_style_snapshot": pack["style_state"]["styles"]["value"],
    "top_value_category_by_research_score": [public_row(r) for r in sorted(value_rows, key=lambda x: x["value_research_score"], reverse=True)[:12]],
    "bottom_value_category_by_research_score": [public_row(r) for r in sorted(value_rows, key=lambda x: x["value_research_score"])[:10]],
    "top_value_or_quality_by_value_exposure": [public_row(r) for r in sorted(value_or_quality_rows, key=lambda x: ((x["value_btop_exp"] or -9), (x["earnings_yield_exp"] or -9)), reverse=True)[:15]],
    "top_value_or_quality_by_60d_ic": [public_row(r) for r in sorted(value_or_quality_rows, key=lambda x: (x["ic_mean_60"] if finite(x["ic_mean_60"]) else -9), reverse=True)[:15]],
    "coverage_gaps_value": [public_row(r) for r in value_rows if (r["coverage_20"] or 0) < 0.5],
    "manifest_counts": {
        "total_resources": len(manifest.get("resources", [])),
        "factor_cache": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "factor_cache"),
        "factor_standard": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "factor_standard"),
        "matrix": sum(1 for r in manifest.get("resources", []) if r.get("source_type") == "matrix"),
    },
}

summary_path = OUT_DIR / "value_research_summary.json"
with summary_path.open("w", encoding="utf-8") as f:
    json.dump(outputs, f, ensure_ascii=False, indent=2)

csv_path = OUT_DIR / "factor_value_screen.csv"
with csv_path.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    for row in sorted(rows, key=lambda x: x["value_research_score"], reverse=True):
        writer.writerow(row)

print(json.dumps({"summary": str(summary_path), "csv": str(csv_path)}, ensure_ascii=False))
