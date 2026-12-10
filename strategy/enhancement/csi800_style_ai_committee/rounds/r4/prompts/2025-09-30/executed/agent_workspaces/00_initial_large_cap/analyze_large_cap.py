import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-09-30.json"
MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-09-30.json"
OUT = Path(__file__).with_name("large_cap_analysis_summary.json")


def finite(x):
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x)


def window_metric(summary, metric, window, default=None):
    try:
        return summary["analysis"]["ic_series"]["windows"][str(window)][metric]
    except KeyError:
        return default


def drawdown(summary, metric, window, default=None):
    try:
        return summary["analysis"]["drawdown"]["windows"][str(window)][metric]
    except KeyError:
        return default


def sign_consistency(values):
    vals = [v for v in values if finite(v)]
    if not vals:
        return 0
    positives = sum(v > 0 for v in vals)
    negatives = sum(v < 0 for v in vals)
    return max(positives, negatives) / len(vals)


feature = json.loads(FEATURE.read_text(encoding="utf-8"))
manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
summaries = feature["factor_summaries"]

rows = []
for code, s in summaries.items():
    if not isinstance(s, dict) or "style_exposure" not in s:
        continue
    expo = s.get("style_exposure") or {}
    ic20 = window_metric(s, "mean", 20)
    ic60 = window_metric(s, "mean", 60)
    ic120 = window_metric(s, "mean", 120)
    ir20 = window_metric(s, "ir", 20)
    ir60 = window_metric(s, "ir", 60)
    ir120 = window_metric(s, "ir", 120)
    gtdd20 = drawdown(s, "group_top_relative_drawdown", 20)
    gtdd60 = drawdown(s, "group_top_relative_drawdown", 60)
    gtdd120 = drawdown(s, "group_top_relative_drawdown", 120)
    size_exp = expo.get("size")
    stability = sign_consistency([ic20, ic60, ic120])
    rows.append(
        {
            "factor": code,
            "display_name": s.get("display_name"),
            "category": s.get("category"),
            "score_path": s.get("score_path"),
            "source_path": s.get("source_path"),
            "latest_non_null": s.get("latest_non_null"),
            "coverage_20": (s.get("windows") or {}).get("20", {}).get("coverage"),
            "size_exposure": size_exp,
            "beta_exposure": expo.get("beta"),
            "value_btop_exposure": expo.get("value_btop"),
            "earnings_yield_exposure": expo.get("earnings_yield"),
            "growth_exposure": expo.get("growth"),
            "ic_mean_20": ic20,
            "ic_mean_60": ic60,
            "ic_mean_120": ic120,
            "ir_20": ir20,
            "ir_60": ir60,
            "ir_120": ir120,
            "latest_ic": (((s.get("analysis") or {}).get("ic_series") or {}).get("latest")),
            "top_relative_drawdown_20": gtdd20,
            "top_relative_drawdown_60": gtdd60,
            "top_relative_drawdown_120": gtdd120,
            "ic_sign_consistency": stability,
        }
    )

def rank_key(r):
    size = r["size_exposure"] if finite(r["size_exposure"]) else -99
    ic20 = r["ic_mean_20"] if finite(r["ic_mean_20"]) else -99
    ic60 = r["ic_mean_60"] if finite(r["ic_mean_60"]) else -99
    dd = r["top_relative_drawdown_60"] if finite(r["top_relative_drawdown_60"]) else -99
    return (
        size,
        ic20,
        ic60,
        r["ic_sign_consistency"],
        dd,
    )

large_cap_positive = sorted(
    [r for r in rows if finite(r["size_exposure"]) and r["size_exposure"] > 0],
    key=rank_key,
    reverse=True,
)
large_cap_negative = sorted(
    [r for r in rows if finite(r["size_exposure"]) and r["size_exposure"] < 0],
    key=lambda r: r["size_exposure"],
)
large_cap_with_recent_ic = sorted(
    [
        r
        for r in rows
        if finite(r["size_exposure"])
        and r["size_exposure"] > 0.05
        and finite(r["ic_mean_20"])
    ],
    key=lambda r: (r["ic_mean_20"], r["ic_mean_60"] if finite(r["ic_mean_60"]) else -99),
    reverse=True,
)

market = feature.get("market_state", {})
style = feature["style_state"]["styles"]["large_cap"]["inputs"]["size"]
all_resources = manifest["resources"]
matrix_resources = [r for r in all_resources if r.get("source_type") == "matrix"]
factor_resources = [r for r in all_resources if r.get("source_type") == "factor_standard"]
cache_resources = [r for r in all_resources if r.get("source_type") == "factor_cache"]

summary = {
    "asof_date": feature["asof_date"],
    "rebalance_date": feature["rebalance_date"],
    "universe": feature["universe"],
    "resource_counts": {
        "matrix": len(matrix_resources),
        "factor_standard": len(factor_resources),
        "factor_cache": len(cache_resources),
    },
    "large_cap_style_state": style,
    "market_state_extract": {
        "returns": market.get("returns"),
        "turnover": market.get("turnover"),
        "fed_model": market.get("fed_model"),
        "index_indicators": market.get("index_indicators"),
        "industry": market.get("industry"),
    },
    "top_size_exposure": large_cap_positive[:30],
    "top_positive_size_and_recent_ic": large_cap_with_recent_ic[:30],
    "most_small_cap_exposure": large_cap_negative[:30],
    "category_size_exposure_summary": {},
}

by_cat = {}
for r in rows:
    by_cat.setdefault(r["category"], []).append(r)
for cat, cat_rows in sorted(by_cat.items()):
    size_vals = [r["size_exposure"] for r in cat_rows if finite(r["size_exposure"])]
    ic20_vals = [r["ic_mean_20"] for r in cat_rows if finite(r["ic_mean_20"])]
    if size_vals:
        summary["category_size_exposure_summary"][cat] = {
            "count": len(cat_rows),
            "size_exposure_mean": sum(size_vals) / len(size_vals),
            "size_exposure_max": max(size_vals),
            "size_exposure_min": min(size_vals),
            "ic20_mean": sum(ic20_vals) / len(ic20_vals) if ic20_vals else None,
        }

OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(OUT)
