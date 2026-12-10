import csv
import json
from pathlib import Path


ROOT = next(parent for parent in Path(__file__).resolve().parents if (parent / "pyproject.toml").exists())
ASOF_DATE = "2024-05-30"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-05-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-05-31.json"
OUT_DIR = Path(__file__).resolve().parent


def get_window(metric, window, key, default=None):
    try:
        return metric["windows"][window][key]
    except KeyError:
        return default


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    if feature["asof_date"] != ASOF_DATE or manifest["asof_date"] != ASOF_DATE:
        raise RuntimeError("asof_date mismatch")

    rows = []
    for factor, summary in feature["factor_summaries"].items():
        analysis = summary.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        style = summary.get("style_exposure", {})
        windows = summary.get("windows", {})
        row = {
            "factor": factor,
            "category": summary.get("category"),
            "display_name": summary.get("display_name"),
            "status": summary.get("status"),
            "last_observed_date": summary.get("last_observed_date"),
            "latest_non_null": summary.get("latest_non_null"),
            "coverage_20": get_window(summary, "20", "coverage"),
            "coverage_60": get_window(summary, "60", "coverage"),
            "coverage_120": get_window(summary, "120", "coverage"),
            "size_exp": style.get("size"),
            "beta_exp": style.get("beta"),
            "growth_exp": style.get("growth"),
            "earnings_yield_exp": style.get("earnings_yield"),
            "value_btop_exp": style.get("value_btop"),
            "ic_latest": ic.get("latest"),
            "ic_mean_20": get_window(ic, "20", "mean"),
            "ic_ir_20": get_window(ic, "20", "ir"),
            "ic_mean_60": get_window(ic, "60", "mean"),
            "ic_ir_60": get_window(ic, "60", "ir"),
            "ic_mean_120": get_window(ic, "120", "mean"),
            "ic_ir_120": get_window(ic, "120", "ir"),
            "top_rel_dd_20": get_window(dd, "20", "group_top_relative_drawdown"),
            "top_rel_dd_60": get_window(dd, "60", "group_top_relative_drawdown"),
            "top_rel_dd_120": get_window(dd, "120", "group_top_relative_drawdown"),
            "ls_dd_20": get_window(dd, "20", "long_short_drawdown"),
            "ls_dd_60": get_window(dd, "60", "long_short_drawdown"),
            "ls_dd_120": get_window(dd, "120", "long_short_drawdown"),
        }
        rows.append(row)

    def ok(row):
        return row["status"] == "ok" and row["last_observed_date"] <= ASOF_DATE

    ok_rows = [row for row in rows if ok(row)]
    positive_size = [row for row in ok_rows if row["size_exp"] is not None and row["size_exp"] > 0]
    high_size = sorted(positive_size, key=lambda r: r["size_exp"], reverse=True)[:40]
    high_size_positive_ic = sorted(
        [row for row in positive_size if (row["ic_mean_60"] or 0) > 0 and (row["ic_mean_120"] or 0) > 0],
        key=lambda r: ((r["size_exp"] or 0), (r["ic_mean_60"] or -9), (r["ic_mean_120"] or -9)),
        reverse=True,
    )[:40]
    quality_large = sorted(
        [
            row
            for row in positive_size
            if row["category"] in {"profit", "value", "growth", "other"}
            and (row["ic_mean_60"] or 0) > 0
            and (row["ic_mean_120"] or 0) > 0
            and (row["top_rel_dd_60"] is None or row["top_rel_dd_60"] > -0.12)
        ],
        key=lambda r: ((r["ic_mean_60"] or -9) + (r["ic_mean_120"] or -9), r["size_exp"] or 0),
        reverse=True,
    )[:50]
    rejected_pure_or_stale = [
        row
        for row in ok_rows
        if row["category"] in {"size", "liquidity", "volatility"}
        or row["last_observed_date"] < ASOF_DATE
    ]

    output_fields = [
        "factor",
        "category",
        "display_name",
        "status",
        "last_observed_date",
        "latest_non_null",
        "coverage_20",
        "coverage_60",
        "coverage_120",
        "size_exp",
        "beta_exp",
        "growth_exp",
        "earnings_yield_exp",
        "value_btop_exp",
        "ic_latest",
        "ic_mean_20",
        "ic_ir_20",
        "ic_mean_60",
        "ic_ir_60",
        "ic_mean_120",
        "ic_ir_120",
        "top_rel_dd_20",
        "top_rel_dd_60",
        "top_rel_dd_120",
        "ls_dd_20",
        "ls_dd_60",
        "ls_dd_120",
    ]

    for name, table in {
        "top_size_exposure.csv": high_size,
        "top_size_positive_ic.csv": high_size_positive_ic,
        "quality_largecap_candidates.csv": quality_large,
        "rejected_pure_or_stale.csv": rejected_pure_or_stale,
    }.items():
        with (OUT_DIR / name).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=output_fields)
            writer.writeheader()
            writer.writerows(table)

    resource_counts = {}
    stale_or_lagged = []
    for resource in manifest["resources"]:
        resource_counts[resource["source_type"]] = resource_counts.get(resource["source_type"], 0) + 1
        max_date = resource.get("max_observed_date")
        if max_date and max_date < ASOF_DATE:
            stale_or_lagged.append(
                {
                    "source_type": resource["source_type"],
                    "name": resource["name"],
                    "max_observed_date": max_date,
                    "path": resource.get("path") or resource.get("source_path") or resource.get("metadata_md"),
                }
            )

    summary = {
        "asof_date": ASOF_DATE,
        "feature_pack_hash": feature.get("feature_pack_hash"),
        "resource_manifest_hash": manifest.get("resource_manifest_hash"),
        "factor_count": len(rows),
        "ok_factor_count": len(ok_rows),
        "positive_size_factor_count": len(positive_size),
        "resource_counts": resource_counts,
        "stale_or_lagged_resources": stale_or_lagged,
        "large_cap_style_state": feature["style_state"]["styles"]["large_cap"],
        "market_state": feature["market_state"],
        "top_size_exposure": high_size[:12],
        "top_size_positive_ic": high_size_positive_ic[:12],
        "quality_largecap_candidates": quality_large[:12],
    }
    (OUT_DIR / "large_cap_initial_analysis_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
