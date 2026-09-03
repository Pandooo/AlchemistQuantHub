#!/usr/bin/env python3
"""Small-cap researcher diagnostics for the 2025-04-30 committee prompt.

This script reads only the feature pack, resource manifest, and matrix metadata
listed in the manifest. It does not read forward returns, holdings, NAV, or
post-rebalance artifacts.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path


def find_project_root(start: Path) -> Path:
    for path in [start, *start.parents]:
        if (path / "config/settings.yaml").exists() and (path / "quant_core").is_dir():
            return path
    raise RuntimeError("Could not locate AQH project root")


ROOT = find_project_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-04-30.json"
OUT = Path(__file__).with_name("small_cap_analysis_summary.json")


def finite(x):
    return isinstance(x, (int, float)) and math.isfinite(x)


def get_window(summary, section, field, window):
    return (
        summary.get("analysis", {})
        .get(section, {})
        .get("windows", {})
        .get(str(window), {})
        .get(field)
    )


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    matrix_metadata = []
    for resource in manifest["resources"]:
        if resource.get("source_type") != "matrix":
            continue
        md = ROOT / resource["metadata_md"]
        text = md.read_text(errors="replace")
        matrix_metadata.append(
            {
                "name": resource["name"],
                "metadata_md": resource["metadata_md"],
                "max_observed_date": resource.get("max_observed_date"),
                "first_heading": next((line.strip() for line in text.splitlines() if line.startswith("#")), ""),
            }
        )

    rows = []
    for code, summary in feature["factor_summaries"].items():
        exposure = summary.get("style_exposure") or {}
        size_exp = exposure.get("size")
        if not finite(size_exp):
            continue
        ic20 = get_window(summary, "ic_series", "mean", 20)
        ic60 = get_window(summary, "ic_series", "mean", 60)
        ic120 = get_window(summary, "ic_series", "mean", 120)
        ir60 = get_window(summary, "ic_series", "ir", 60)
        dd20 = get_window(summary, "drawdown", "group_top_relative_drawdown", 20)
        lsdd20 = get_window(summary, "drawdown", "long_short_drawdown", 20)
        coverage20 = summary.get("windows", {}).get("20", {}).get("coverage")
        small_exp = -size_exp
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "source_path": summary.get("source_path"),
                "score_path": summary.get("score_path"),
                "small_exposure": small_exp,
                "size_exposure": size_exp,
                "beta_exposure": exposure.get("beta"),
                "growth_exposure": exposure.get("growth"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "value_btop_exposure": exposure.get("value_btop"),
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir60": ir60,
                "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
                "coverage20": coverage20,
                "top_relative_drawdown20": dd20,
                "long_short_drawdown20": lsdd20,
                "last_observed_date": summary.get("last_observed_date"),
            }
        )

    def score(row):
        return (
            0.20 * max(row["small_exposure"], 0.0)
            + 0.35 * (row["ic60_mean"] if finite(row["ic60_mean"]) else -1.0)
            + 0.25 * (row["ic120_mean"] if finite(row["ic120_mean"]) else -1.0)
            + 0.15 * (row["ic20_mean"] if finite(row["ic20_mean"]) else -1.0)
            + 0.05 * (row["latest_ic"] if finite(row["latest_ic"]) else -1.0)
        )

    small_positive = [r for r in rows if r["small_exposure"] > 0]
    small_positive_ic = [
        r
        for r in rows
        if r["small_exposure"] > 0.05
        and finite(r["ic60_mean"])
        and finite(r["ic120_mean"])
        and r["ic60_mean"] > 0
        and r["ic120_mean"] > 0
        and (r["coverage20"] or 0) >= 0.95
    ]
    ranked = sorted(small_positive_ic, key=score, reverse=True)

    selected_codes = [
        "UMR_2M",
        "REVERSE_2M_NONOPENLIMIT",
        "MIN_AMOUNT_5D",
        "EP_OLS_TTM",
        "HOLDER_NUMBER_QOQ",
    ]
    rejected_codes = [
        "SM_MKT_CAP",
        "MKT_CAP",
        "AMOUNT_1M",
        "BP_MRQ_PCT_1Y",
        "HOLDER_NUMBER",
        "REVERSE_12M_NONLIMIT",
        "AOG",
    ]
    by_code = {r["factor"]: r for r in rows}

    result = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "feature_pack_hash": feature["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "market_state": feature["market_state"],
        "small_cap_style_state": feature["style_state"]["styles"]["small_cap"],
        "factor_universe_counts": {
            "with_size_exposure": len(rows),
            "positive_small_exposure": len(small_positive),
            "positive_small_exposure_by_category": dict(Counter(r["category"] for r in small_positive)),
            "small_exp_gt_0p05_positive_ic60_ic120_coverage95": len(small_positive_ic),
            "factor_pool": feature["factor_pool"],
        },
        "ranked_small_cap_candidates_top20": ranked[:20],
        "selected_factor_details": {code: by_code.get(code) for code in selected_codes},
        "rejected_factor_details": {code: by_code.get(code) for code in rejected_codes},
        "matrix_metadata_read": matrix_metadata,
        "read_paths": [
            str(FEATURE_PACK.relative_to(ROOT)),
            str(RESOURCE_MANIFEST.relative_to(ROOT)),
            *[m["metadata_md"] for m in matrix_metadata],
        ],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()
