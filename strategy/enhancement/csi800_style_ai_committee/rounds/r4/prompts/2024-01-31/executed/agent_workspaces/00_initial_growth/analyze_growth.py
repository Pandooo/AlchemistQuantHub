import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-01-31.json"
OUT = Path(__file__).with_name("growth_analysis_summary.json")


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def round_or_none(value, n=6):
    if value is None:
        return None
    try:
        return round(float(value), n)
    except Exception:
        return value


with FEATURE_PACK.open("r", encoding="utf-8") as f:
    pack = json.load(f)
with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
    manifest = json.load(f)

rows = []
for code, item in pack["factor_summaries"].items():
    ic = get(item, ["analysis", "ic_series"], {})
    dd = get(item, ["analysis", "drawdown"], {})
    ic_windows = ic.get("windows", {}) if isinstance(ic, dict) else {}
    dd_windows = dd.get("windows", {}) if isinstance(dd, dict) else {}
    style = item.get("style_exposure") or {}
    coverage_20 = get(item, ["windows", "20", "coverage"])
    coverage_60 = get(item, ["windows", "60", "coverage"])
    coverage_120 = get(item, ["windows", "120", "coverage"])
    ic20 = get(ic_windows, ["20", "mean"])
    ic60 = get(ic_windows, ["60", "mean"])
    ic120 = get(ic_windows, ["120", "mean"])
    ir20 = get(ic_windows, ["20", "ir"])
    ir60 = get(ic_windows, ["60", "ir"])
    ir120 = get(ic_windows, ["120", "ir"])
    latest_ic = ic.get("latest") if isinstance(ic, dict) else None
    long_short_dd_60 = get(dd_windows, ["60", "long_short_drawdown"])
    top_rel_dd_60 = get(dd_windows, ["60", "group_top_relative_drawdown"])
    growth_exp = style.get("growth")
    value_exp = style.get("value_btop")
    earn_exp = style.get("earnings_yield")
    size_exp = style.get("size")
    beta_exp = style.get("beta")
    # Ranking score is only an evidence sorter, not a portfolio optimizer.
    score = 0.0
    for x, weight in [(ic20, 0.25), (ic60, 0.35), (ic120, 0.25), (latest_ic, 0.15)]:
        if x is not None:
            score += weight * float(x)
    if growth_exp is not None:
        score += 0.05 * float(growth_exp)
    if value_exp is not None and value_exp < 0:
        score += 0.02 * abs(float(value_exp))
    if long_short_dd_60 is not None:
        score += 0.02 * float(long_short_dd_60)
    rows.append(
        {
            "factor": code,
            "category": item.get("category"),
            "display_name": item.get("display_name"),
            "status": item.get("status"),
            "last_observed_date": item.get("last_observed_date"),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "coverage_20": round_or_none(coverage_20),
            "coverage_60": round_or_none(coverage_60),
            "coverage_120": round_or_none(coverage_120),
            "latest_non_null": item.get("latest_non_null"),
            "n_symbols": item.get("n_symbols"),
            "latest_ic": round_or_none(latest_ic),
            "ic20_mean": round_or_none(ic20),
            "ic60_mean": round_or_none(ic60),
            "ic120_mean": round_or_none(ic120),
            "ir20": round_or_none(ir20),
            "ir60": round_or_none(ir60),
            "ir120": round_or_none(ir120),
            "ls_dd_60": round_or_none(long_short_dd_60),
            "top_rel_dd_60": round_or_none(top_rel_dd_60),
            "growth_exposure": round_or_none(growth_exp),
            "size_exposure": round_or_none(size_exp),
            "value_btop_exposure": round_or_none(value_exp),
            "earnings_yield_exposure": round_or_none(earn_exp),
            "beta_exposure": round_or_none(beta_exp),
            "evidence_sort_score": round_or_none(score),
        }
    )

growth_category = [r for r in rows if r["category"] == "growth" and r["status"] == "ok"]
growth_positive = [
    r
    for r in rows
    if r["status"] == "ok"
    and r["growth_exposure"] is not None
    and r["growth_exposure"] > 0.15
    and (r["ic60_mean"] or 0) > 0
    and (r["coverage_20"] or 0) >= 0.95
]
growth_category_sorted = sorted(
    growth_category,
    key=lambda r: (
        (r["ic60_mean"] or -9),
        (r["ic20_mean"] or -9),
        (r["growth_exposure"] or -9),
    ),
    reverse=True,
)
growth_positive_sorted = sorted(growth_positive, key=lambda r: r["evidence_sort_score"], reverse=True)

market = pack["market_state"]
style_state = pack["style_state"]["styles"]["growth"]["inputs"]["growth"]

summary = {
    "asof_date": pack["asof_date"],
    "rebalance_date": pack["rebalance_date"],
    "resource_manifest_max_observed_after_asof": [
        r for r in manifest["resources"] if r.get("max_observed_date") and r["max_observed_date"] > pack["asof_date"]
    ],
    "market_state_extract": {
        "benchmark_returns": market["returns"]["benchmark"]["return_windows"],
        "benchmark_vol": market["returns"]["benchmark"]["vol_windows"],
        "wanda_latest": market["returns"]["wanda_market_return"]["latest"],
        "turnover_median_percentile_2y": market["turnover"]["median_turnover_percentile_2y"],
        "fed_spread": market["fed_model"]["fed_spread"],
        "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
        "pe_ttm_percentile_5y": market["index_indicators"]["pe_ttm"]["percentile_5y"],
        "pb_lf_percentile_5y": market["index_indicators"]["pb_lf"]["percentile_5y"],
        "dividend_yield_percentile_5y": market["index_indicators"]["dividend_yield_ttm"]["percentile_5y"],
        "top_industry_returns_20": market["industry"]["top_industry_returns"]["20"][:5],
        "top_industry_returns_60": market["industry"]["top_industry_returns"]["60"][:5],
    },
    "growth_style_extract": {
        "cross_section_mean_percentile_1y": style_state["cross_section_mean_percentile_1y"],
        "latest_cross_section": style_state["latest_cross_section"],
        "cross_section_mean_windows": style_state["cross_section_mean_windows"],
        "benchmark_weighted_mean": style_state["benchmark_weighted_mean"],
    },
    "top_growth_category_by_ic60": growth_category_sorted[:25],
    "top_positive_growth_exposure_by_evidence_score": growth_positive_sorted[:30],
    "all_growth_category": growth_category_sorted,
    "rejection_watchlist": sorted(
        [
            r
            for r in rows
            if r["category"] in {"growth", "momentum", "liquidity", "sentiment"}
            and ((r["ic60_mean"] or 0) < 0 or (r["ic20_mean"] or 0) < -0.03)
        ],
        key=lambda r: ((r["ic60_mean"] or 0), (r["ic20_mean"] or 0)),
    )[:30],
}

OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"wrote": str(OUT), "top_growth_count": len(growth_category), "positive_growth_exposure_count": len(growth_positive)}, ensure_ascii=False))
