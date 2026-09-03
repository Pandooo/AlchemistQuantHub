from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-11-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-11-28.json"
OUT_DIR = Path(__file__).resolve().parent


def _num(value, default=None):
    return default if value is None else value


def _ic(factor: dict, window: str, field: str):
    return factor.get("analysis", {}).get("ic_series", {}).get("windows", {}).get(window, {}).get(field)


def _dd(factor: dict, window: str, field: str = "long_short_drawdown"):
    return factor.get("analysis", {}).get("drawdown", {}).get("windows", {}).get(window, {}).get(field)


def _coverage(factor: dict, window: str = "20"):
    return factor.get("windows", {}).get(window, {}).get("coverage")


def _style(factor: dict, key: str):
    return factor.get("style_exposure", {}).get(key)


def factor_row(code: str, factor: dict) -> dict:
    latest_non_null = factor.get("latest_non_null") or 0
    n_symbols = factor.get("n_symbols") or 0
    latest_coverage = latest_non_null / n_symbols if n_symbols else None
    category = factor.get("category")
    growth_exposure = _style(factor, "growth")
    value_btop = _style(factor, "value_btop")
    earnings_yield = _style(factor, "earnings_yield")
    size = _style(factor, "size")
    ic20 = _ic(factor, "20", "mean")
    ic60 = _ic(factor, "60", "mean")
    ic120 = _ic(factor, "120", "mean")
    ir20 = _ic(factor, "20", "ir")
    ir60 = _ic(factor, "60", "ir")
    ir120 = _ic(factor, "120", "ir")
    dd20 = _dd(factor, "20")
    dd60 = _dd(factor, "60")
    dd120 = _dd(factor, "120")
    score = 0.0
    if category == "growth":
        score += 1.0
    if category in {"profit", "sentiment"}:
        score += 0.25
    for value, weight in [(ic20, 2.0), (ic60, 1.5), (ic120, 1.0)]:
        if isinstance(value, (int, float)):
            score += weight * value
    for value, weight in [(ir20, 0.15), (ir60, 0.1), (ir120, 0.05)]:
        if isinstance(value, (int, float)):
            score += weight * value
    if isinstance(growth_exposure, (int, float)):
        score += 0.75 * growth_exposure
    if isinstance(value_btop, (int, float)):
        score -= 0.15 * max(value_btop, 0.0)
    if isinstance(latest_coverage, (int, float)):
        score += 0.25 * latest_coverage
    if isinstance(dd20, (int, float)):
        score += 0.2 * dd20
    return {
        "factor": code,
        "display_name": factor.get("display_name"),
        "category": category,
        "last_observed_date": factor.get("last_observed_date"),
        "latest_non_null": latest_non_null,
        "latest_coverage": latest_coverage,
        "latest_std": factor.get("latest_std"),
        "growth_exposure": growth_exposure,
        "value_btop_exposure": value_btop,
        "earnings_yield_exposure": earnings_yield,
        "size_exposure": size,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "dd20_long_short": dd20,
        "dd60_long_short": dd60,
        "dd120_long_short": dd120,
        "screen_score": score,
        "score_path": factor.get("score_path"),
        "source_path": factor.get("source_path"),
    }


def main() -> None:
    with FEATURE_PACK.open("r", encoding="utf-8") as f:
        pack = json.load(f)
    with RESOURCE_MANIFEST.open("r", encoding="utf-8") as f:
        manifest = json.load(f)

    rows = [factor_row(code, factor) for code, factor in pack["factor_summaries"].items()]
    growth_like = [
        row
        for row in rows
        if row["category"] in {"growth", "profit", "sentiment", "momentum"}
        and row["latest_coverage"] is not None
        and row["latest_coverage"] >= 0.9
        and row["latest_std"] not in (None, 0)
    ]
    growth_like.sort(key=lambda row: row["screen_score"], reverse=True)

    growth_only = [row for row in rows if row["category"] == "growth"]
    growth_only.sort(key=lambda row: row["screen_score"], reverse=True)

    stale = [
        row for row in rows
        if row["last_observed_date"] != pack["asof_date"]
    ]

    matrix_resources = [
        resource for resource in manifest["resources"]
        if resource.get("source_type") == "matrix"
    ]
    factor_cache_resources = [
        resource for resource in manifest["resources"]
        if resource.get("source_type") == "factor_cache"
    ]

    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "factor_count": len(rows),
        "growth_factor_count": len(growth_only),
        "top_growth_like": growth_like[:25],
        "top_growth_only": growth_only[:25],
        "stale_factors": stale,
        "style_state_growth": pack["style_state"]["styles"]["growth"],
        "market_state": pack["market_state"],
        "resource_counts": {
            "matrix": len(matrix_resources),
            "factor_cache": len(factor_cache_resources),
        },
        "matrix_metadata_paths": [r.get("metadata_md") for r in matrix_resources],
    }

    with (OUT_DIR / "growth_factor_screen.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    fieldnames = list(growth_like[0].keys()) if growth_like else []
    with (OUT_DIR / "growth_factor_screen.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(growth_like)

    print(json.dumps({
        "top_growth_like": growth_like[:10],
        "stale_factors": stale,
        "resource_counts": summary["resource_counts"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
