#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-01-31.json"
OUT_DIR = Path(__file__).resolve().parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def get_window(summary: dict, section: str, metric: str, window: str) -> float | None:
    try:
        value = summary["analysis"][section]["windows"][window][metric]
    except KeyError:
        return None
    return value if isinstance(value, (int, float)) else None


def sign(value: float | None) -> int:
    if value is None:
        return 0
    return 1 if value > 0 else -1 if value < 0 else 0


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    asof = parse_date(feature["asof_date"])

    future_resources = []
    for resource in manifest["resources"]:
        max_date = parse_date(resource.get("max_observed_date"))
        if max_date and max_date > asof:
            future_resources.append(
                {
                    "name": resource.get("name"),
                    "source_type": resource.get("source_type"),
                    "max_observed_date": resource.get("max_observed_date"),
                }
            )

    rows = []
    for code, summary in feature["factor_summaries"].items():
        analysis = summary.get("analysis", {})
        ic = analysis.get("ic_series", {})
        drawdown = analysis.get("drawdown", {})
        style = summary.get("style_exposure", {})
        windows = summary.get("windows", {})
        row = {
            "factor": code,
            "display_name": summary.get("display_name"),
            "category": summary.get("category"),
            "status": summary.get("status"),
            "latest_non_null": summary.get("latest_non_null"),
            "coverage_20": windows.get("20", {}).get("coverage"),
            "coverage_60": windows.get("60", {}).get("coverage"),
            "coverage_120": windows.get("120", {}).get("coverage"),
            "growth_exposure": style.get("growth"),
            "beta_exposure": style.get("beta"),
            "size_exposure": style.get("size"),
            "earnings_yield_exposure": style.get("earnings_yield"),
            "value_btop_exposure": style.get("value_btop"),
            "ic_latest": ic.get("latest"),
            "ic_20_mean": get_window(summary, "ic_series", "mean", "20"),
            "ic_60_mean": get_window(summary, "ic_series", "mean", "60"),
            "ic_120_mean": get_window(summary, "ic_series", "mean", "120"),
            "ic_20_ir": get_window(summary, "ic_series", "ir", "20"),
            "ic_60_ir": get_window(summary, "ic_series", "ir", "60"),
            "ic_120_ir": get_window(summary, "ic_series", "ir", "120"),
            "top_dd_20": get_window(summary, "drawdown", "group_top_relative_drawdown", "20"),
            "top_dd_60": get_window(summary, "drawdown", "group_top_relative_drawdown", "60"),
            "top_dd_120": get_window(summary, "drawdown", "group_top_relative_drawdown", "120"),
            "ls_dd_20": get_window(summary, "drawdown", "long_short_drawdown", "20"),
            "ls_dd_60": get_window(summary, "drawdown", "long_short_drawdown", "60"),
            "ls_dd_120": get_window(summary, "drawdown", "long_short_drawdown", "120"),
            "score_path": summary.get("score_path"),
            "source_path": summary.get("source_path"),
        }
        row["ic_positive_windows"] = (
            sign(row["ic_20_mean"]) + sign(row["ic_60_mean"]) + sign(row["ic_120_mean"])
        )
        row["growth_logic_flag"] = (
            row["category"] in {"growth", "profit", "sentiment"}
            and (row["growth_exposure"] is not None and row["growth_exposure"] > -0.05)
        )
        coverage = row["coverage_60"] or 0.0
        ic60 = row["ic_60_mean"] or 0.0
        ic120 = row["ic_120_mean"] or 0.0
        ic20 = row["ic_20_mean"] or 0.0
        growth_exp = row["growth_exposure"] or 0.0
        dd20 = abs(row["top_dd_20"] or 0.0)
        row["growth_research_score"] = (
            1.6 * ic60
            + 0.9 * ic120
            + 0.4 * ic20
            + 0.08 * growth_exp
            + 0.03 * coverage
            - 0.10 * dd20
        )
        rows.append(row)

    def clean_for_json(row: dict) -> dict:
        return {k: v for k, v in row.items() if k not in {"score_path", "source_path"}}

    growth_candidates = [
        r
        for r in rows
        if r["status"] == "ok"
        and (r["coverage_60"] or 0) >= 0.90
        and r["growth_logic_flag"]
    ]
    by_research_score = sorted(
        growth_candidates,
        key=lambda r: (
            r["growth_research_score"],
            r["ic_60_mean"] or -999,
            r["ic_120_mean"] or -999,
        ),
        reverse=True,
    )
    by_growth_exposure = sorted(
        [r for r in rows if r["growth_exposure"] is not None],
        key=lambda r: r["growth_exposure"],
        reverse=True,
    )
    by_ic60_all = sorted(
        [r for r in rows if r["status"] == "ok" and (r["coverage_60"] or 0) >= 0.90],
        key=lambda r: (r["ic_60_mean"] if r["ic_60_mean"] is not None else -999),
        reverse=True,
    )
    rejected_growth_like = sorted(
        [
            r
            for r in growth_candidates
            if (r["ic_20_mean"] or 0) < -0.05
            or (r["top_dd_20"] is not None and r["top_dd_20"] < -0.20)
            or (r["ic_120_mean"] is not None and r["ic_120_mean"] < -0.02)
        ],
        key=lambda r: (r["ic_20_mean"] or 0, r["top_dd_20"] or 0),
    )

    csv_path = OUT_DIR / "growth_factor_screen.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    style_growth = feature["style_state"]["styles"]["growth"]["inputs"]["growth"]
    market = feature["market_state"]
    resource_type_counts = {}
    for resource in manifest["resources"]:
        resource_type_counts[resource.get("source_type")] = (
            resource_type_counts.get(resource.get("source_type"), 0) + 1
        )

    output = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_sha256": sha256_file(FEATURE_PACK),
        "resource_manifest_sha256": sha256_file(RESOURCE_MANIFEST),
        "feature_pack_embedded_hash": feature.get("feature_pack_hash"),
        "resource_manifest_embedded_hash": manifest.get("resource_manifest_hash"),
        "resource_type_counts": resource_type_counts,
        "future_resource_count": len(future_resources),
        "future_resources": future_resources[:20],
        "style_growth_state": {
            "last_observed_date": style_growth.get("last_observed_date"),
            "cross_section_mean_percentile_1y": style_growth.get("cross_section_mean_percentile_1y"),
            "latest_cross_section": style_growth.get("latest_cross_section"),
            "cross_section_mean_windows": style_growth.get("cross_section_mean_windows"),
            "benchmark_weighted_mean": style_growth.get("benchmark_weighted_mean"),
        },
        "market_state_extract": {
            "fed_model": market.get("fed_model"),
            "benchmark_returns": market.get("returns", {}).get("benchmark"),
            "turnover": market.get("turnover"),
            "pe_ttm": market.get("index_indicators", {}).get("pe_ttm"),
            "pb_lf": market.get("index_indicators", {}).get("pb_lf"),
            "dividend_yield_ttm": market.get("index_indicators", {}).get("dividend_yield_ttm"),
            "top_industry_returns": market.get("industry", {}).get("top_industry_returns"),
        },
        "factor_pool": feature.get("factor_pool"),
        "score_summary": {
            "n_rows": len(rows),
            "median_ic_60_growth_candidates": median(
                [r["ic_60_mean"] for r in growth_candidates if r["ic_60_mean"] is not None]
            ),
            "median_ic_20_growth_candidates": median(
                [r["ic_20_mean"] for r in growth_candidates if r["ic_20_mean"] is not None]
            ),
            "median_growth_exposure_growth_candidates": median(
                [r["growth_exposure"] for r in growth_candidates if r["growth_exposure"] is not None]
            ),
        },
        "top_growth_research_score": [clean_for_json(r) for r in by_research_score[:20]],
        "top_growth_exposure": [clean_for_json(r) for r in by_growth_exposure[:20]],
        "top_ic60_all_categories": [clean_for_json(r) for r in by_ic60_all[:20]],
        "rejected_growth_like": [clean_for_json(r) for r in rejected_growth_like[:20]],
    }

    out_json = OUT_DIR / "growth_research_tables.json"
    out_json.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(out_json)
    print(csv_path)


if __name__ == "__main__":
    main()
