from __future__ import annotations

import json
from pathlib import Path


ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "pyproject.toml").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-10-31.json"
OUT = Path(__file__).with_name("value_research_summary.json")


def window(metric: dict, key: str, field: str, default=None):
    return (((metric or {}).get("windows") or {}).get(key) or {}).get(field, default)


def ic_window(summary: dict, key: str, field: str, default=None):
    return (((summary.get("analysis") or {}).get("ic_series") or {}).get("windows") or {}).get(key, {}).get(field, default)


def dd_window(summary: dict, key: str, field: str, default=None):
    return (((summary.get("analysis") or {}).get("drawdown") or {}).get("windows") or {}).get(key, {}).get(field, default)


def fnum(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
factors = feature_pack["factor_summaries"]

factor_rows = []
for code, item in factors.items():
    exposure = item.get("style_exposure") or {}
    latest_non_null = item.get("latest_non_null") or 0
    n_symbols = item.get("n_symbols") or feature_pack.get("universe", {}).get("n_symbols") or 800
    coverage_latest = latest_non_null / n_symbols if n_symbols else None
    row = {
        "factor": code,
        "display_name": item.get("display_name"),
        "category": item.get("category"),
        "source_path": item.get("source_path"),
        "score_path": item.get("score_path"),
        "status": item.get("status"),
        "latest_non_null": latest_non_null,
        "coverage_latest": coverage_latest,
        "coverage_20": window(item, "20", "coverage"),
        "coverage_60": window(item, "60", "coverage"),
        "coverage_120": window(item, "120", "coverage"),
        "value_btop_exposure": exposure.get("value_btop"),
        "earnings_yield_exposure": exposure.get("earnings_yield"),
        "growth_exposure": exposure.get("growth"),
        "size_exposure": exposure.get("size"),
        "beta_exposure": exposure.get("beta"),
        "ic_latest": ((item.get("analysis") or {}).get("ic_series") or {}).get("latest"),
        "ic_mean_20": ic_window(item, "20", "mean"),
        "ic_ir_20": ic_window(item, "20", "ir"),
        "ic_mean_60": ic_window(item, "60", "mean"),
        "ic_ir_60": ic_window(item, "60", "ir"),
        "ic_mean_120": ic_window(item, "120", "mean"),
        "ic_ir_120": ic_window(item, "120", "ir"),
        "top_rel_dd_20": dd_window(item, "20", "group_top_relative_drawdown"),
        "top_rel_dd_60": dd_window(item, "60", "group_top_relative_drawdown"),
        "top_rel_dd_120": dd_window(item, "120", "group_top_relative_drawdown"),
        "ls_dd_20": dd_window(item, "20", "long_short_drawdown"),
        "ls_dd_60": dd_window(item, "60", "long_short_drawdown"),
        "ls_dd_120": dd_window(item, "120", "long_short_drawdown"),
    }
    value_signal = max(fnum(row["value_btop_exposure"]), fnum(row["earnings_yield_exposure"]))
    durability = (
        fnum(row["ic_mean_20"]) * 0.4
        + fnum(row["ic_mean_60"]) * 0.35
        + fnum(row["ic_mean_120"]) * 0.25
    )
    drawdown_penalty = abs(min(fnum(row["top_rel_dd_20"]), fnum(row["top_rel_dd_60"]), fnum(row["top_rel_dd_120"])))
    coverage_penalty = max(0.0, 0.8 - fnum(row["coverage_latest"])) * 0.5
    trap_penalty = max(0.0, -fnum(row["growth_exposure"])) * 0.02 + max(0.0, -fnum(row["ic_mean_60"])) * 0.4
    row["value_relevance_score"] = value_signal + durability * 2.0 - drawdown_penalty * 0.25 - coverage_penalty - trap_penalty
    factor_rows.append(row)

value_like = [
    r for r in factor_rows
    if max(fnum(r["value_btop_exposure"]), fnum(r["earnings_yield_exposure"])) >= 0.35
]
value_like_sorted = sorted(
    value_like,
    key=lambda r: (
        r["value_relevance_score"],
        fnum(r["ic_mean_20"]),
        fnum(r["ic_mean_60"]),
        fnum(r["coverage_latest"]),
    ),
    reverse=True,
)

category_value = [r for r in factor_rows if r["category"] == "value"]
category_value_sorted = sorted(
    category_value,
    key=lambda r: (
        fnum(r["ic_mean_20"]),
        fnum(r["ic_mean_60"]),
        fnum(r["coverage_latest"]),
        -abs(fnum(r["top_rel_dd_120"])),
    ),
    reverse=True,
)

def compact(rows, n=20):
    keys = [
        "factor",
        "display_name",
        "category",
        "coverage_latest",
        "coverage_20",
        "value_btop_exposure",
        "earnings_yield_exposure",
        "growth_exposure",
        "size_exposure",
        "beta_exposure",
        "ic_latest",
        "ic_mean_20",
        "ic_ir_20",
        "ic_mean_60",
        "ic_ir_60",
        "ic_mean_120",
        "ic_ir_120",
        "top_rel_dd_120",
        "ls_dd_120",
        "value_relevance_score",
        "score_path",
        "source_path",
    ]
    return [{k: r.get(k) for k in keys} for r in rows[:n]]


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

summary = {
    "feature_pack": {
        "path": str(FEATURE_PACK.relative_to(ROOT)),
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
        "factor_count": len(factors),
        "factor_categories": feature_pack.get("factor_pool", {}).get("categories"),
    },
    "market_state": feature_pack.get("market_state"),
    "value_style_state": feature_pack.get("style_state", {}).get("styles", {}).get("value"),
    "top_value_like_by_combined_score": compact(value_like_sorted, 30),
    "top_category_value_by_recent_ic": compact(category_value_sorted, 30),
    "negative_or_trap_value_candidates": compact(
        sorted(
            [
                r for r in category_value
                if fnum(r["ic_mean_20"]) < 0
                or fnum(r["ic_mean_60"]) < 0
                or fnum(r["coverage_latest"]) < 0.75
                or fnum(r["top_rel_dd_120"]) < -0.20
            ],
            key=lambda r: (fnum(r["ic_mean_20"]), fnum(r["coverage_latest"])),
        ),
        30,
    ),
    "matrix_resources": matrix_resources,
}
OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(OUT)
