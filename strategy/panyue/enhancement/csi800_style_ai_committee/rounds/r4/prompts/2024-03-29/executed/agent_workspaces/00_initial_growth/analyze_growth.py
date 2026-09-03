import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-03-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-03-29.json"
OUT = Path(__file__).resolve().parent


def as_float(value, default=0.0):
    try:
        if value is None:
            return default
        value = float(value)
        if math.isnan(value) or math.isinf(value):
            return default
        return value
    except Exception:
        return default


def window_metric(summary, metric, window, default=0.0):
    return as_float(
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(str(window), {})
        .get(metric),
        default,
    )


def drawdown(summary, column, window, default=0.0):
    return as_float(
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(str(window), {})
        .get(column),
        default,
    )


def coverage(summary, window, default=0.0):
    return as_float(summary.get("windows", {}).get(str(window), {}).get("coverage"), default)


def zscore(values, value):
    if not values:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((x - mean) ** 2 for x in values) / max(len(values) - 1, 1)
    std = math.sqrt(var)
    if std <= 1e-12:
        return 0.0
    return (value - mean) / std


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    feature_pack = json.load(f)
with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
    manifest = json.load(f)

summaries = feature_pack["factor_summaries"]
rows = []
for code, summary in summaries.items():
    if summary.get("status") != "ok":
        continue
    style = summary.get("style_exposure", {})
    ic20 = window_metric(summary, "mean", 20)
    ic60 = window_metric(summary, "mean", 60)
    ic120 = window_metric(summary, "mean", 120)
    ir20 = window_metric(summary, "ir", 20)
    ir60 = window_metric(summary, "ir", 60)
    ir120 = window_metric(summary, "ir", 120)
    latest_ic = as_float(summary.get("analysis", {}).get("ic_series", {}).get("latest"))
    dd20 = drawdown(summary, "long_short_drawdown", 20)
    dd60 = drawdown(summary, "long_short_drawdown", 60)
    dd120 = drawdown(summary, "long_short_drawdown", 120)
    top_dd20 = drawdown(summary, "group_top_relative_drawdown", 20)
    c20 = coverage(summary, 20)
    c60 = coverage(summary, 60)
    c120 = coverage(summary, 120)
    growth_exp = as_float(style.get("growth"))
    beta_exp = as_float(style.get("beta"))
    size_exp = as_float(style.get("size"))
    ey_exp = as_float(style.get("earnings_yield"))
    btop_exp = as_float(style.get("value_btop"))
    consistency = min(ic20, ic60, ic120)
    recent_accel = ic20 - ic120
    # Value judgment score, not an optimizer: prefer true growth exposure,
    # positive PIT IC, adequate coverage, and avoid extreme drawdown/beta noise.
    research_score = (
        1.45 * growth_exp
        + 1.30 * ic60
        + 0.80 * ic20
        + 0.55 * ic120
        + 0.20 * ir60
        + 0.15 * recent_accel
        + 0.15 * min(c20, c60, c120)
        - 0.25 * abs(beta_exp)
        - 0.18 * max(0.0, -dd60)
        - 0.10 * max(0.0, -top_dd20)
    )
    rows.append(
        {
            "factor": code,
            "display_name": summary.get("display_name"),
            "category": summary.get("category"),
            "source_path": summary.get("source_path"),
            "score_path": summary.get("score_path"),
            "last_observed_date": summary.get("last_observed_date"),
            "latest_non_null": summary.get("latest_non_null"),
            "coverage_20": c20,
            "coverage_60": c60,
            "coverage_120": c120,
            "growth_exposure": growth_exp,
            "beta_exposure": beta_exp,
            "size_exposure": size_exp,
            "earnings_yield_exposure": ey_exp,
            "value_btop_exposure": btop_exp,
            "ic_latest": latest_ic,
            "ic_mean_20": ic20,
            "ic_mean_60": ic60,
            "ic_mean_120": ic120,
            "ir_20": ir20,
            "ir_60": ir60,
            "ir_120": ir120,
            "ic_consistency_floor": consistency,
            "ic_recent_accel": recent_accel,
            "long_short_dd_20": dd20,
            "long_short_dd_60": dd60,
            "long_short_dd_120": dd120,
            "top_relative_dd_20": top_dd20,
            "research_score": research_score,
        }
    )

growth_exposures = [r["growth_exposure"] for r in rows]
ic60s = [r["ic_mean_60"] for r in rows]
for r in rows:
    r["growth_exposure_z"] = zscore(growth_exposures, r["growth_exposure"])
    r["ic60_z"] = zscore(ic60s, r["ic_mean_60"])

positive_growth = sorted(
    [r for r in rows if r["growth_exposure"] > 0 and r["coverage_20"] >= 0.95],
    key=lambda x: x["research_score"],
    reverse=True,
)
pure_growth = sorted(
    [
        r
        for r in rows
        if r["growth_exposure"] > 0.05
        and r["ic_mean_60"] > 0
        and r["ic_mean_120"] > 0
        and r["coverage_20"] >= 0.95
    ],
    key=lambda x: (x["growth_exposure"], x["ic_mean_60"]),
    reverse=True,
)
negative_growth = sorted(rows, key=lambda x: x["growth_exposure"])[:20]
top_all = sorted(rows, key=lambda x: x["research_score"], reverse=True)[:40]

def quantile(values, q):
    vals = sorted(values)
    if not vals:
        return None
    pos = (len(vals) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return vals[lo]
    return vals[lo] * (hi - pos) + vals[hi] * (pos - lo)


category_stats = {}
for category in sorted({r["category"] for r in rows}):
    subset = [r for r in rows if r["category"] == category]
    category_stats[category] = {
        "count": len(subset),
        "growth_exposure_mean": sum(r["growth_exposure"] for r in subset) / len(subset),
        "growth_exposure_median": quantile([r["growth_exposure"] for r in subset], 0.5),
        "ic20_mean_median": quantile([r["ic_mean_20"] for r in subset], 0.5),
        "ic60_mean_median": quantile([r["ic_mean_60"] for r in subset], 0.5),
        "ic120_mean_median": quantile([r["ic_mean_120"] for r in subset], 0.5),
        "dd60_median": quantile([r["long_short_dd_60"] for r in subset], 0.5),
        "positive_growth_count": sum(1 for r in subset if r["growth_exposure"] > 0),
        "positive_ic60_count": sum(1 for r in subset if r["ic_mean_60"] > 0),
    }

factor_pool_stats = {
    "count": len(rows),
    "growth_exposure_quantiles": {
        "p10": quantile(growth_exposures, 0.1),
        "p25": quantile(growth_exposures, 0.25),
        "p50": quantile(growth_exposures, 0.5),
        "p75": quantile(growth_exposures, 0.75),
        "p90": quantile(growth_exposures, 0.9),
    },
    "positive_growth_count": sum(1 for r in rows if r["growth_exposure"] > 0),
    "positive_growth_and_positive_ic60_count": sum(
        1 for r in rows if r["growth_exposure"] > 0 and r["ic_mean_60"] > 0
    ),
    "positive_growth_and_all_window_positive_ic_count": sum(
        1
        for r in rows
        if r["growth_exposure"] > 0
        and r["ic_mean_20"] > 0
        and r["ic_mean_60"] > 0
        and r["ic_mean_120"] > 0
    ),
    "category_stats": category_stats,
}

factor_resources = [
    {
        "name": r.get("name"),
        "source_type": r.get("source_type"),
        "role": r.get("role"),
        "path": r.get("path"),
        "source_path": r.get("source_path"),
        "metadata_md": r.get("metadata_md"),
        "max_observed_date": r.get("max_observed_date"),
    }
    for r in manifest.get("resources", [])
    if r.get("source_type") in {"factor_cache", "factor_standard"}
]
matrix_resources = [
    {
        "name": r.get("name"),
        "role": r.get("role"),
        "metadata_md": r.get("metadata_md"),
        "max_observed_date": r.get("max_observed_date"),
    }
    for r in manifest.get("resources", [])
    if r.get("source_type") == "matrix"
]

out = {
    "feature_pack": {
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
        "factor_count": len(summaries),
        "hash": feature_pack.get("feature_pack_hash"),
    },
    "market_state": feature_pack.get("market_state"),
    "style_growth": feature_pack.get("style_state", {}).get("styles", {}).get("growth"),
    "style_value": feature_pack.get("style_state", {}).get("styles", {}).get("value"),
    "candidate_tables": {
        "positive_growth_ranked": positive_growth[:25],
        "pure_growth_ranked": pure_growth[:25],
        "top_all_by_research_score": top_all,
        "most_negative_growth_exposure": negative_growth,
    },
    "factor_pool_stats": factor_pool_stats,
    "resource_summary": {
        "factor_resource_count": len(factor_resources),
        "matrix_resource_count": len(matrix_resources),
        "matrix_resources": matrix_resources,
    },
}

(OUT / "growth_analysis_summary.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
)
(OUT / "growth_factor_ranking.json").write_text(
    json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
)

print(json.dumps({
    "wrote": [
        str((OUT / "growth_analysis_summary.json").relative_to(ROOT)),
        str((OUT / "growth_factor_ranking.json").relative_to(ROOT)),
    ],
    "positive_growth_top5": [
        {
            "factor": r["factor"],
            "display_name": r["display_name"],
            "growth_exposure": round(r["growth_exposure"], 4),
            "ic20": round(r["ic_mean_20"], 4),
            "ic60": round(r["ic_mean_60"], 4),
            "ic120": round(r["ic_mean_120"], 4),
            "dd60": round(r["long_short_dd_60"], 4),
            "score": round(r["research_score"], 4),
        }
        for r in positive_growth[:5]
    ],
}, ensure_ascii=False, indent=2))
