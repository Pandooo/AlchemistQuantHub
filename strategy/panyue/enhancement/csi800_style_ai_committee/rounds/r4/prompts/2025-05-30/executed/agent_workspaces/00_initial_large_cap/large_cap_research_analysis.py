from __future__ import annotations

import json
import math
from pathlib import Path


HERE = Path(__file__).resolve()
ROOT = next(p for p in HERE.parents if p.name == "AlchemistQuantHub")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-05-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-05-30.json"
OUT = Path(__file__).with_name("large_cap_research_summary.json")


def safe_float(value):
    if value is None:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def window_metric(summary, section, window, metric):
    return safe_float(
        summary.get("analysis", {})
        .get(section, {})
        .get("windows", {})
        .get(str(window), {})
        .get(metric)
    )


def factor_row(code, summary):
    exposure = summary.get("style_exposure") or {}
    cov = safe_float(summary.get("latest_non_null"))
    n = safe_float(summary.get("n_symbols")) or 800.0
    coverage_ratio = cov / n if cov is not None and n else None
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "coverage": cov,
        "coverage_ratio": coverage_ratio,
        "size_exposure": safe_float(exposure.get("size")),
        "beta_exposure": safe_float(exposure.get("beta")),
        "earnings_yield_exposure": safe_float(exposure.get("earnings_yield")),
        "growth_exposure": safe_float(exposure.get("growth")),
        "value_btop_exposure": safe_float(exposure.get("value_btop")),
        "ic20_mean": window_metric(summary, "ic_series", 20, "mean"),
        "ic60_mean": window_metric(summary, "ic_series", 60, "mean"),
        "ic120_mean": window_metric(summary, "ic_series", 120, "mean"),
        "ir20": window_metric(summary, "ic_series", 20, "ir"),
        "ir60": window_metric(summary, "ic_series", 60, "ir"),
        "ir120": window_metric(summary, "ic_series", 120, "ir"),
        "dd20_top_rel": window_metric(summary, "drawdown", 20, "group_top_relative_drawdown"),
        "dd60_top_rel": window_metric(summary, "drawdown", 60, "group_top_relative_drawdown"),
        "dd120_top_rel": window_metric(summary, "drawdown", 120, "group_top_relative_drawdown"),
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
    }


def desc_sort(rows, key):
    return sorted(rows, key=lambda x: (x.get(key) is not None, x.get(key) or -1e9), reverse=True)


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    fp = json.load(f)
with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
    rm = json.load(f)

rows = [factor_row(code, summary) for code, summary in fp["factor_summaries"].items()]
eligible = [
    r
    for r in rows
    if (r["coverage"] or 0) >= 700
    and (r["size_exposure"] or -999) > 0
]
robust_positive = [
    r
    for r in eligible
    if (r["size_exposure"] or -999) >= 0.10
    and (r["ic20_mean"] or -999) > 0
    and (r["ic60_mean"] or -999) > 0
    and (r["ic120_mean"] or -999) > 0
]

selected_codes = [
    "ABCM_V3_LONG",
    "EP_TTM",
    "NP_TTM",
    "ATR_12M",
    "TURNOVER_12M",
]
rejected_codes = [
    "QFII_MKTCAP",
    "KLINE_CSP_PROXY",
    "MOMENTUM_12M",
    "RECON_EPTTM_ZSCORE",
    "AOG",
    "CON_FORECAST_NP_3MCHG",
]

matrix_resources = [
    {
        "name": r.get("name"),
        "role": r.get("role"),
        "metadata_md": r.get("metadata_md"),
        "max_observed_date": r.get("max_observed_date"),
    }
    for r in rm["resources"]
    if r.get("source_type") == "matrix"
]

summary = {
    "asof_date": fp["asof_date"],
    "rebalance_date": fp["rebalance_date"],
    "feature_pack_hash": fp.get("feature_pack_hash"),
    "resource_manifest_hash": rm.get("resource_manifest_hash"),
    "market_state": fp["market_state"],
    "large_cap_style_state": fp["style_state"]["styles"]["large_cap"],
    "factor_pool_counts": {
        "total": len(rows),
        "coverage_ge_700_and_positive_size": len(eligible),
        "robust_positive_size_and_ic": len(robust_positive),
        "category_counts": fp["factor_pool"]["categories"],
    },
    "top_size_exposure": desc_sort(rows, "size_exposure")[:15],
    "robust_large_cap_candidates_by_ir60": desc_sort(robust_positive, "ir60")[:25],
    "selected_factor_metrics": [r for r in rows if r["factor"] in selected_codes],
    "rejected_factor_metrics": [r for r in rows if r["factor"] in rejected_codes],
    "matrix_resources": matrix_resources,
}

OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(OUT)
