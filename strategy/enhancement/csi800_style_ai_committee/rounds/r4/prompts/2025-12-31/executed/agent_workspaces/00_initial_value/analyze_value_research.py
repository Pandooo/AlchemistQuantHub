from __future__ import annotations

import json
from pathlib import Path
from statistics import median


def find_repo_root(start: Path) -> Path:
    for path in [start, *start.parents]:
        if (path / "pyproject.toml").exists() and (path / "strategy").exists():
            return path
    raise RuntimeError("Cannot locate AQH repository root")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-12-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-12-31.json"
OUTPUT = Path(__file__).resolve().parent / "value_research_summary.json"


def safe_get(obj: dict, *keys, default=None):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def as_float(value, default=0.0):
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def summarize_factor(code: str, item: dict, stale_codes: set[str]) -> dict:
    exp = item.get("style_exposure") or {}
    analysis = item.get("analysis") or {}
    ic = safe_get(analysis, "ic_series", "windows", default={}) or {}
    dd = safe_get(analysis, "drawdown", "windows", default={}) or {}
    value_alignment = (
        0.55 * as_float(exp.get("value_btop"))
        + 0.45 * as_float(exp.get("earnings_yield"))
        - 0.15 * abs(as_float(exp.get("growth")))
    )
    recent_quality = (
        0.50 * as_float(safe_get(ic, "60", "mean"))
        + 0.35 * as_float(safe_get(ic, "120", "mean"))
        + 0.15 * as_float(safe_get(ic, "20", "mean"))
    )
    coverage = as_float(item.get("latest_non_null")) / max(as_float(item.get("n_symbols"), 800), 1.0)
    drawdown_penalty = abs(as_float(safe_get(dd, "20", "group_top_relative_drawdown")))
    data_penalty = 0.08 if code in stale_codes else 0.0
    if coverage < 0.85:
        data_penalty += 0.08
    value_score = value_alignment + recent_quality - 0.15 * drawdown_penalty - data_penalty
    return {
        "factor": code,
        "category": item.get("category"),
        "display_name": item.get("display_name"),
        "last_observed_date": item.get("last_observed_date"),
        "latest_non_null": item.get("latest_non_null"),
        "coverage": coverage,
        "value_btop": exp.get("value_btop"),
        "earnings_yield": exp.get("earnings_yield"),
        "beta": exp.get("beta"),
        "size": exp.get("size"),
        "growth": exp.get("growth"),
        "ic20_mean": safe_get(ic, "20", "mean"),
        "ic20_ir": safe_get(ic, "20", "ir"),
        "ic60_mean": safe_get(ic, "60", "mean"),
        "ic120_mean": safe_get(ic, "120", "mean"),
        "top_rel_dd20": safe_get(dd, "20", "group_top_relative_drawdown"),
        "long_short_dd20": safe_get(dd, "20", "long_short_drawdown"),
        "analysis_dir": safe_get(analysis, "analysis_dir"),
        "score_path": item.get("score_path"),
        "source_path": item.get("source_path"),
        "stale": code in stale_codes,
        "value_alignment": value_alignment,
        "recent_quality": recent_quality,
        "value_score": value_score,
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    stale_codes = {
        r["name"]
        for r in manifest["resources"]
        if r.get("source_type") == "factor_cache" and r.get("max_observed_date") != feature_pack["asof_date"]
    }

    rows = [
        summarize_factor(code, item, stale_codes)
        for code, item in feature_pack["factor_summaries"].items()
    ]
    valid = [r for r in rows if r["latest_non_null"] and r["latest_non_null"] > 0]
    value_rows = [r for r in rows if r["category"] == "value"]
    value_like = [
        r
        for r in valid
        if as_float(r["value_btop"]) > 0.20 or as_float(r["earnings_yield"]) > 0.20
    ]
    anti_value_winners = [
        r
        for r in valid
        if as_float(r["value_btop"]) < -0.20
        and as_float(r["earnings_yield"]) < -0.15
        and as_float(r["ic20_mean"]) > 0.10
    ]
    value_traps = [
        r
        for r in value_like
        if as_float(r["ic20_mean"]) < -0.15 and as_float(r["ic60_mean"]) < 0.0
    ]

    by_category: dict[str, list[dict]] = {}
    for row in valid:
        by_category.setdefault(row["category"], []).append(row)
    category_summary = {}
    for category, cat_rows in by_category.items():
        category_summary[category] = {
            "n": len(cat_rows),
            "median_ic20": median(as_float(r["ic20_mean"]) for r in cat_rows),
            "median_ic60": median(as_float(r["ic60_mean"]) for r in cat_rows),
            "median_ic120": median(as_float(r["ic120_mean"]) for r in cat_rows),
            "median_value_btop": median(as_float(r["value_btop"]) for r in cat_rows),
            "median_earnings_yield": median(as_float(r["earnings_yield"]) for r in cat_rows),
        }

    result = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "style_value_state": feature_pack["style_state"]["styles"]["value"],
        "stale_cache_codes": sorted(stale_codes),
        "category_summary": category_summary,
        "value_factor_table": sorted(value_rows, key=lambda r: as_float(r["value_score"]), reverse=True),
        "value_like_top": sorted(value_like, key=lambda r: as_float(r["value_score"]), reverse=True)[:20],
        "anti_value_recent_winners": sorted(anti_value_winners, key=lambda r: as_float(r["ic20_mean"]), reverse=True)[:20],
        "value_trap_candidates": sorted(value_traps, key=lambda r: as_float(r["ic20_mean"]))[:20],
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
