import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-12-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-12-31.json"
OUT_DIR = Path(__file__).resolve().parent


def pick(dct, path, default=None):
    cur = dct
    for key in path:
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


def main():
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    cache_paths = {
        item["name"]: item.get("path")
        for item in manifest["resources"]
        if item.get("source_type") == "factor_cache"
    }
    standard_paths = {
        item["name"]: item.get("source_path")
        for item in manifest["resources"]
        if item.get("source_type") == "factor_standard"
    }

    rows = []
    for code, summary in pack["factor_summaries"].items():
        analysis = summary.get("analysis", {})
        ic = analysis.get("ic_series", {}).get("windows", {})
        drawdown = analysis.get("drawdown", {}).get("windows", {})
        exposure = summary.get("style_exposure", {})
        latest_non_null = as_float(summary.get("latest_non_null"))
        n_symbols = as_float(summary.get("n_symbols"))
        coverage_latest = latest_non_null / n_symbols if n_symbols else 0.0
        ic20 = as_float(pick(ic, ["20", "mean"]))
        ic60 = as_float(pick(ic, ["60", "mean"]))
        ic120 = as_float(pick(ic, ["120", "mean"]))
        ir20 = as_float(pick(ic, ["20", "ir"]))
        dd20 = as_float(pick(drawdown, ["20", "group_top_relative_drawdown"]))
        growth_exp = as_float(exposure.get("growth"), default=None)
        value_exp = as_float(exposure.get("value_btop"), default=None)
        ey_exp = as_float(exposure.get("earnings_yield"), default=None)
        beta_exp = as_float(exposure.get("beta"), default=None)
        size_exp = as_float(exposure.get("size"), default=None)
        current_usable = coverage_latest >= 0.90 and growth_exp is not None
        score = (
            0.35 * ic20
            + 0.25 * ic60
            + 0.20 * ic120
            + 0.15 * max(growth_exp or 0.0, 0.0)
            + 0.05 * min(max(coverage_latest, 0.0), 1.0)
            + 0.05 * max(dd20, -1.0)
        )
        rows.append(
            {
                "factor": code,
                "category": summary.get("category"),
                "display_name": summary.get("display_name"),
                "latest_non_null": latest_non_null,
                "coverage_latest": coverage_latest,
                "growth_exp": growth_exp,
                "value_btop_exp": value_exp,
                "earnings_yield_exp": ey_exp,
                "beta_exp": beta_exp,
                "size_exp": size_exp,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "ir20": ir20,
                "latest_ic": as_float(pick(analysis, ["ic_series", "latest"])),
                "dd20_top_rel": dd20,
                "analysis_dir": pick(analysis, ["analysis_dir"]),
                "score_path": summary.get("score_path") or cache_paths.get(code),
                "standard_path": summary.get("source_path") or standard_paths.get(code),
                "current_usable": current_usable,
                "growth_research_score": score,
            }
        )

    growth_rows = [r for r in rows if r["category"] == "growth"]
    usable_growth_rows = [r for r in growth_rows if r["current_usable"]]
    rank_rows = sorted(usable_growth_rows, key=lambda r: r["growth_research_score"], reverse=True)
    exposure_rows = sorted(
        [r for r in rows if r["growth_exp"] is not None and r["current_usable"]],
        key=lambda r: r["growth_exp"],
        reverse=True,
    )

    csv_path = OUT_DIR / "growth_factor_rank.csv"
    fieldnames = [
        "factor",
        "category",
        "display_name",
        "coverage_latest",
        "growth_exp",
        "value_btop_exp",
        "earnings_yield_exp",
        "beta_exp",
        "size_exp",
        "ic20",
        "ic60",
        "ic120",
        "ir20",
        "latest_ic",
        "dd20_top_rel",
        "current_usable",
        "growth_research_score",
        "score_path",
        "standard_path",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rank_rows:
            writer.writerow({k: row.get(k) for k in fieldnames})

    summary = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "factor_count": len(rows),
        "growth_factor_count": len(growth_rows),
        "usable_growth_factor_count": len(usable_growth_rows),
        "top_growth_score": rank_rows[:15],
        "top_growth_exposure_all_categories": exposure_rows[:15],
        "market_state": pack["market_state"],
        "growth_style_state": pack["style_state"]["styles"]["growth"],
        "data_gaps": [
            {
                "factor": r["factor"],
                "reason": "latest score coverage below 90% or CNE5 exposure unavailable",
                "latest_non_null": r["latest_non_null"],
                "coverage_latest": r["coverage_latest"],
                "growth_exp": r["growth_exp"],
            }
            for r in growth_rows
            if not r["current_usable"]
        ],
    }
    summary_path = OUT_DIR / "growth_research_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"csv": str(csv_path), "summary": str(summary_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
