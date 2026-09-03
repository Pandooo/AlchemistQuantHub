from __future__ import annotations

import csv
import json
from pathlib import Path


def _find_root(start: Path) -> Path:
    for parent in [start, *start.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError("Cannot locate AQH project root")


ROOT = _find_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-02-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-02-28.json"
OUT_JSON = Path(__file__).with_name("growth_initial_screen_summary.json")
OUT_CSV = Path(__file__).with_name("growth_initial_factor_rank.csv")


def _window_metric(summary: dict, group: str, window: str, key: str):
    return summary.get("analysis", {}).get(group, {}).get("windows", {}).get(window, {}).get(key)


def _clip(value, lo=-1.0, hi=1.0) -> float:
    if value is None:
        return 0.0
    return max(lo, min(hi, float(value)))


def _score_factor(code: str, summary: dict) -> float:
    category = summary.get("category")
    style = summary.get("style_exposure") or {}
    growth_exposure = style.get("growth")
    coverage20 = summary.get("windows", {}).get("20", {}).get("coverage") or 0.0
    dd20 = _window_metric(summary, "drawdown", "20", "group_top_relative_drawdown") or 0.0
    ir20 = _window_metric(summary, "ic_series", "20", "ir") or 0.0
    ir60 = _window_metric(summary, "ic_series", "60", "ir") or 0.0
    ir120 = _window_metric(summary, "ic_series", "120", "ir") or 0.0

    score = 0.55 * ir20 + 0.75 * ir60 + 0.70 * ir120
    score += 0.70 * _clip(growth_exposure)
    if category == "growth":
        score += 0.80
    elif category in {"profit", "sentiment"}:
        score += 0.25
    elif category == "momentum":
        score -= 0.15
    elif category in {"size", "liquidity", "value"}:
        score -= 0.35

    if coverage20 < 0.90:
        score -= 2.0
    if dd20 < -0.25:
        score -= 0.35
    if code.startswith("FORECAST_"):
        score -= 0.15
    return score


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    resource_by_name = {r["name"]: r for r in manifest["resources"] if "name" in r}

    rows = []
    for code, summary in feature["factor_summaries"].items():
        style = summary.get("style_exposure") or {}
        row = {
            "factor": code,
            "display_name": summary.get("display_name"),
            "category": summary.get("category"),
            "score": _score_factor(code, summary),
            "growth_exposure": style.get("growth"),
            "size_exposure": style.get("size"),
            "value_btop_exposure": style.get("value_btop"),
            "earnings_yield_exposure": style.get("earnings_yield"),
            "ic20_mean": _window_metric(summary, "ic_series", "20", "mean"),
            "ir20": _window_metric(summary, "ic_series", "20", "ir"),
            "ic60_mean": _window_metric(summary, "ic_series", "60", "mean"),
            "ir60": _window_metric(summary, "ic_series", "60", "ir"),
            "ic120_mean": _window_metric(summary, "ic_series", "120", "mean"),
            "ir120": _window_metric(summary, "ic_series", "120", "ir"),
            "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
            "latest_ic_date": summary.get("analysis", {}).get("ic_series", {}).get("last_observed_date"),
            "coverage20": summary.get("windows", {}).get("20", {}).get("coverage"),
            "latest_non_null": summary.get("latest_non_null"),
            "drawdown20": _window_metric(summary, "drawdown", "20", "group_top_relative_drawdown"),
            "drawdown60": _window_metric(summary, "drawdown", "60", "group_top_relative_drawdown"),
            "drawdown120": _window_metric(summary, "drawdown", "120", "group_top_relative_drawdown"),
            "source_path": summary.get("source_path"),
            "score_path": summary.get("score_path"),
            "max_observed_date": (resource_by_name.get(code) or {}).get("max_observed_date"),
        }
        rows.append(row)

    rows.sort(key=lambda r: r["score"], reverse=True)
    focus_categories = {"growth", "profit", "sentiment"}
    focus_rows = [r for r in rows if r["category"] in focus_categories and (r["coverage20"] or 0) >= 0.90]
    rejected_noise = [
        r for r in rows
        if r["category"] in {"size", "liquidity", "momentum"}
        and r["score"] > 1.0
    ][:12]

    summary = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_hash": feature["feature_pack_hash"],
        "factor_pool": feature["factor_pool"],
        "market_state": feature["market_state"],
        "style_state_growth": feature["style_state"]["styles"]["growth"],
        "top_focus_rows": focus_rows[:25],
        "top_all_rows": rows[:25],
        "rejected_noise_candidates": rejected_noise,
        "resource_manifest_hash": manifest.get("resource_manifest_hash"),
    }

    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    with OUT_CSV.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
