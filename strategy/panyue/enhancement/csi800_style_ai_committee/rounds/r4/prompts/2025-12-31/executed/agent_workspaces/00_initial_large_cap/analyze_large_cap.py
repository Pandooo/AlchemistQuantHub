#!/usr/bin/env python3
import csv
import json
from pathlib import Path


ROOT = next(
    p
    for p in Path(__file__).resolve().parents
    if (p / "README.md").exists() and (p / "strategy").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-12-31.json"
OUT_DIR = Path(__file__).resolve().parent


def pick(obj, path, default=None):
    cur = obj
    for key in path:
        if cur is None:
            return default
        if isinstance(cur, dict):
            cur = cur.get(key)
        else:
            return default
    return default if cur is None else cur


def fnum(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


with FEATURE_PACK.open("r", encoding="utf-8") as fh:
    pack = json.load(fh)

rows = []
for code, item in pack["factor_summaries"].items():
    analysis = item.get("analysis", {})
    ic = analysis.get("ic_series", {})
    dd = analysis.get("drawdown", {})
    style = item.get("style_exposure", {}) or {}
    windows = item.get("windows", {}) or {}
    row = {
        "factor": code,
        "display_name": item.get("display_name"),
        "category": item.get("category"),
        "status": item.get("status"),
        "latest_non_null": item.get("latest_non_null"),
        "n_symbols": item.get("n_symbols"),
        "source_path": item.get("source_path"),
        "score_path": item.get("score_path"),
        "size_exposure": style.get("size"),
        "beta_exposure": style.get("beta"),
        "growth_exposure": style.get("growth"),
        "value_btop_exposure": style.get("value_btop"),
        "earnings_yield_exposure": style.get("earnings_yield"),
        "ic20_mean": pick(ic, ["windows", "20", "mean"]),
        "ic60_mean": pick(ic, ["windows", "60", "mean"]),
        "ic120_mean": pick(ic, ["windows", "120", "mean"]),
        "ic20_ir": pick(ic, ["windows", "20", "ir"]),
        "ic60_ir": pick(ic, ["windows", "60", "ir"]),
        "ic120_ir": pick(ic, ["windows", "120", "ir"]),
        "latest_ic": ic.get("latest"),
        "dd20_top_rel": pick(dd, ["windows", "20", "group_top_relative_drawdown"]),
        "dd60_top_rel": pick(dd, ["windows", "60", "group_top_relative_drawdown"]),
        "dd120_top_rel": pick(dd, ["windows", "120", "group_top_relative_drawdown"]),
        "coverage20": pick(windows, ["20", "coverage"]),
        "coverage60": pick(windows, ["60", "coverage"]),
        "coverage120": pick(windows, ["120", "coverage"]),
    }
    # Value-judgment score for sorting only: positive large-cap exposure with recent
    # IC support and tolerable recent top-group drawdown.
    row["large_cap_sort_score"] = (
        2.0 * fnum(row["size_exposure"])
        + 1.2 * fnum(row["ic20_mean"])
        + 0.8 * fnum(row["ic60_mean"])
        + 0.4 * fnum(row["ic120_mean"])
        + 0.2 * fnum(row["beta_exposure"])
        + 0.15 * min(fnum(row["dd20_top_rel"]), 0.0)
    )
    rows.append(row)

rows_sorted = sorted(
    rows,
    key=lambda r: (
        r["large_cap_sort_score"],
        fnum(r["size_exposure"]),
        fnum(r["ic20_mean"]),
    ),
    reverse=True,
)

fieldnames = list(rows_sorted[0].keys())
rank_csv = OUT_DIR / "large_cap_factor_rank.csv"
with rank_csv.open("w", encoding="utf-8", newline="") as fh:
    writer = csv.DictWriter(fh, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows_sorted)

positive_size = [r for r in rows if r["size_exposure"] is not None and fnum(r["size_exposure"]) > 0.05]
positive_ic = [
    r
    for r in positive_size
    if fnum(r["ic20_mean"]) > 0 and fnum(r["ic60_mean"]) > 0 and fnum(r["coverage20"], 1.0) >= 0.9
]
negative_size_recent = [
    r
    for r in rows
    if r["size_exposure"] is not None and fnum(r["size_exposure"]) < -0.05 and fnum(r["ic20_mean"]) > 0
]
large_size_but_bad_ic = [
    r
    for r in positive_size
    if fnum(r["ic20_mean"]) < 0 and fnum(r["ic60_mean"]) < 0
]

summary = {
    "asof_date": pack["asof_date"],
    "rebalance_date": pack["rebalance_date"],
    "large_cap_style_state": pack["style_state"]["styles"]["large_cap"],
    "market_state": pack["market_state"],
    "top_by_large_cap_sort_score": rows_sorted[:25],
    "positive_size_and_positive_recent_ic": sorted(
        positive_ic,
        key=lambda r: (fnum(r["ic20_mean"]) + fnum(r["ic60_mean"]) + fnum(r["size_exposure"])),
        reverse=True,
    )[:25],
    "negative_size_but_positive_recent_ic": sorted(
        negative_size_recent,
        key=lambda r: fnum(r["ic20_mean"]) + fnum(r["ic60_mean"]),
        reverse=True,
    )[:25],
    "large_size_but_bad_recent_ic": sorted(
        large_size_but_bad_ic,
        key=lambda r: fnum(r["size_exposure"]),
        reverse=True,
    )[:25],
    "counts": {
        "all_factors": len(rows),
        "positive_size_gt_0_05": len(positive_size),
        "positive_size_and_positive_20_60_ic": len(positive_ic),
        "negative_size_lt_minus_0_05_but_positive_20d_ic": len(negative_size_recent),
        "positive_size_but_negative_20_60_ic": len(large_size_but_bad_ic),
    },
}
summary_path = OUT_DIR / "large_cap_research_summary.json"
with summary_path.open("w", encoding="utf-8") as fh:
    json.dump(summary, fh, ensure_ascii=False, indent=2)

print(json.dumps({"rank_csv": str(rank_csv), "summary_json": str(summary_path), "counts": summary["counts"]}, ensure_ascii=False))
