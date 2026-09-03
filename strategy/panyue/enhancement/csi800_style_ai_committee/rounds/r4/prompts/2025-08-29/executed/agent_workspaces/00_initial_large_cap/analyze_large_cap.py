#!/usr/bin/env python3
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
WORKSPACE = Path(__file__).resolve().parent
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-08-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-08-29.json"


def get_ic(summary, window, field):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(str(window), {})
        .get(field)
    )


def get_drawdown(summary, window, field):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(str(window), {})
        .get(field)
    )


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    rows = []
    for code, summary in feature["factor_summaries"].items():
        exposures = summary.get("style_exposure", {})
        ic20 = get_ic(summary, 20, "mean")
        ic60 = get_ic(summary, 60, "mean")
        ic120 = get_ic(summary, 120, "mean")
        ir20 = get_ic(summary, 20, "ir")
        ir60 = get_ic(summary, 60, "ir")
        ir120 = get_ic(summary, 120, "ir")
        dd20 = get_drawdown(summary, 20, "group_top_relative_drawdown")
        dd60 = get_drawdown(summary, 60, "group_top_relative_drawdown")
        dd120 = get_drawdown(summary, 120, "group_top_relative_drawdown")
        coverage20 = summary.get("windows", {}).get("20", {}).get("coverage")
        coverage60 = summary.get("windows", {}).get("60", {}).get("coverage")
        coverage120 = summary.get("windows", {}).get("120", {}).get("coverage")
        size = exposures.get("size")
        beta = exposures.get("beta")
        value_btop = exposures.get("value_btop")
        earnings_yield = exposures.get("earnings_yield")
        growth = exposures.get("growth")
        ic_score = sum(x or 0 for x in [ic20, ic60, ic120])
        stability_penalty = abs((ic20 or 0) - (ic120 or 0))
        drawdown_penalty = abs(dd60 or 0)
        large_cap_score = (size or 0) * 2.0 + ic_score - stability_penalty * 0.35 - drawdown_penalty * 0.2
        rows.append(
            {
                "factor": code,
                "category": summary.get("category"),
                "display_name": summary.get("display_name"),
                "source_path": summary.get("source_path"),
                "score_path": summary.get("score_path"),
                "size": size,
                "beta": beta,
                "value_btop": value_btop,
                "earnings_yield": earnings_yield,
                "growth": growth,
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "dd20_top_rel": dd20,
                "dd60_top_rel": dd60,
                "dd120_top_rel": dd120,
                "coverage20": coverage20,
                "coverage60": coverage60,
                "coverage120": coverage120,
                "latest_non_null": summary.get("latest_non_null"),
                "n_symbols": summary.get("n_symbols"),
                "large_cap_score": large_cap_score,
            }
        )

    top_size = sorted(rows, key=lambda r: (r["size"] is not None, r["size"] or -999), reverse=True)[:30]
    positive_size_good_ic = sorted(
        [
            r
            for r in rows
            if (r["size"] or 0) > 0
            and (r["coverage60"] or 0) >= 0.95
            and (r["ic120_mean"] or 0) > 0
            and (r["ic60_mean"] or 0) > -0.02
            and (r["dd60_top_rel"] or -1) > -0.16
        ],
        key=lambda r: r["large_cap_score"],
        reverse=True,
    )[:40]
    size_category = sorted(
        [r for r in rows if r["category"] == "size"],
        key=lambda r: r["large_cap_score"],
        reverse=True,
    )
    quality_largecap = sorted(
        [
            r
            for r in rows
            if r["category"] in {"profit", "value", "liquidity"}
            and (r["size"] or 0) > 0.05
            and (r["ic120_mean"] or 0) > 0
            and (r["coverage60"] or 0) >= 0.95
        ],
        key=lambda r: r["large_cap_score"],
        reverse=True,
    )[:30]

    category_summary = {}
    for r in rows:
        bucket = category_summary.setdefault(r["category"], {"n": 0, "avg_size": 0.0, "avg_ic60": 0.0})
        bucket["n"] += 1
        bucket["avg_size"] += r["size"] or 0
        bucket["avg_ic60"] += r["ic60_mean"] or 0
    for bucket in category_summary.values():
        bucket["avg_size"] /= bucket["n"]
        bucket["avg_ic60"] /= bucket["n"]

    matrix_resources = [
        {
            "name": item["name"],
            "role": item.get("role"),
            "metadata_md": item.get("metadata_md"),
            "max_observed_date": item.get("max_observed_date"),
        }
        for item in manifest["resources"]
        if item.get("source_type") == "matrix"
    ]

    output = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "market_state": feature["market_state"],
        "style_state_large_cap": feature["style_state"]["styles"]["large_cap"],
        "category_summary": category_summary,
        "top_size_exposure": top_size,
        "positive_size_good_ic": positive_size_good_ic,
        "size_category": size_category,
        "quality_largecap": quality_largecap,
        "matrix_resources": matrix_resources,
    }
    (WORKSPACE / "large_cap_analysis.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (WORKSPACE / "large_cap_factor_table.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["large_cap_score"], reverse=True))


if __name__ == "__main__":
    main()
