from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path


ROOT = next(
    p
    for p in Path(__file__).resolve().parents
    if (p / "README.md").exists() and (p / "strategy").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-03-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-03-31.json"
OUT_DIR = Path(__file__).resolve().parent


def get(d: dict, *path, default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def fnum(x, default=0.0) -> float:
    try:
        if x is None:
            return default
        return float(x)
    except (TypeError, ValueError):
        return default


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())

    rows: list[dict] = []
    for code, s in fp["factor_summaries"].items():
        ic = get(s, "analysis", "ic_series", "windows", default={}) or {}
        dd = get(s, "analysis", "drawdown", "windows", default={}) or {}
        exposure = s.get("style_exposure") or {}
        coverage_latest = fnum(s.get("latest_non_null")) / fnum(s.get("n_symbols"), 1.0)
        row = {
            "factor": code,
            "display_name": s.get("display_name"),
            "category": s.get("category"),
            "coverage_latest": coverage_latest,
            "growth_exposure": fnum(exposure.get("growth")),
            "size_exposure": fnum(exposure.get("size")),
            "earnings_yield_exposure": fnum(exposure.get("earnings_yield")),
            "value_btop_exposure": fnum(exposure.get("value_btop")),
            "beta_exposure": fnum(exposure.get("beta")),
            "ic_latest": fnum(get(s, "analysis", "ic_series", "latest")),
            "ic20_mean": fnum(get(ic, "20", "mean")),
            "ic20_ir": fnum(get(ic, "20", "ir")),
            "ic60_mean": fnum(get(ic, "60", "mean")),
            "ic60_ir": fnum(get(ic, "60", "ir")),
            "ic120_mean": fnum(get(ic, "120", "mean")),
            "ic120_ir": fnum(get(ic, "120", "ir")),
            "topdd20": fnum(get(dd, "20", "group_top_relative_drawdown")),
            "topdd60": fnum(get(dd, "60", "group_top_relative_drawdown")),
            "topdd120": fnum(get(dd, "120", "group_top_relative_drawdown")),
            "lsdd20": fnum(get(dd, "20", "long_short_drawdown")),
            "lsdd60": fnum(get(dd, "60", "long_short_drawdown")),
            "lsdd120": fnum(get(dd, "120", "long_short_drawdown")),
            "score_path": s.get("score_path"),
            "source_path": s.get("source_path"),
        }
        # Value judgement score: demand growth exposure and recent/medium IC, while
        # penalizing sparse coverage and severe recent top-group drawdown.
        growth_fit = max(row["growth_exposure"], 0.0)
        recent_ic = 0.45 * row["ic20_mean"] + 0.35 * row["ic60_mean"] + 0.20 * row["ic120_mean"]
        drawdown_penalty = min(abs(row["topdd20"]), 0.50) * 0.15
        coverage_penalty = max(0.0, 0.95 - row["coverage_latest"]) * 0.50
        style_mismatch_penalty = max(0.0, -row["growth_exposure"]) * 0.20
        row["growth_value_score"] = recent_ic + 0.18 * growth_fit - drawdown_penalty - coverage_penalty - style_mismatch_penalty
        rows.append(row)

    growth_like = [
        r
        for r in rows
        if r["category"] in {"growth", "sentiment", "profit"}
        and r["coverage_latest"] >= 0.90
        and r["growth_exposure"] > 0
    ]
    growth_like.sort(key=lambda r: r["growth_value_score"], reverse=True)

    high_ic_all = sorted(rows, key=lambda r: r["ic20_mean"], reverse=True)[:25]
    growth_category = sorted([r for r in rows if r["category"] == "growth"], key=lambda r: r["growth_value_score"], reverse=True)
    rejected_growth = sorted(
        [r for r in rows if r["category"] == "growth"],
        key=lambda r: (r["growth_exposure"], r["ic20_mean"], r["ic60_mean"]),
    )[:20]

    market = fp["market_state"]
    style = fp["style_state"]["styles"]["growth"]["inputs"]["growth"]
    audit = {
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "resource_manifest_hash_in_file": rm.get("resource_manifest_hash"),
        "resource_manifest_resource_counts": {
            k: sum(1 for item in rm["resources"] if item.get("source_type") == k)
            for k in sorted({item.get("source_type") for item in rm["resources"]})
        },
        "asof_date": fp.get("asof_date"),
        "rebalance_date": fp.get("rebalance_date"),
    }
    category_summary = {}
    for category in sorted({r["category"] for r in rows}):
        sub = [r for r in rows if r["category"] == category]
        category_summary[category] = {
            "n": len(sub),
            "median_ic20": statistics.median(r["ic20_mean"] for r in sub),
            "median_ic60": statistics.median(r["ic60_mean"] for r in sub),
            "median_ic120": statistics.median(r["ic120_mean"] for r in sub),
            "median_growth_exposure": statistics.median(r["growth_exposure"] for r in sub),
            "positive_growth_exposure_count": sum(r["growth_exposure"] > 0 for r in sub),
        }
    top25_recent_ic = sorted(rows, key=lambda r: r["ic20_mean"], reverse=True)[:25]
    category_summary["_recent_ic_top25"] = {
        "negative_growth_exposure_count": sum(r["growth_exposure"] < 0 for r in top25_recent_ic),
        "median_growth_exposure": statistics.median(r["growth_exposure"] for r in top25_recent_ic),
    }
    growth_rows = [r for r in rows if r["category"] == "growth"]
    category_summary["_growth_pool"] = {
        "positive_ic20_count": sum(r["ic20_mean"] > 0 for r in growth_rows),
        "positive_ic60_count": sum(r["ic60_mean"] > 0 for r in growth_rows),
        "positive_ic120_count": sum(r["ic120_mean"] > 0 for r in growth_rows),
        "positive_all_three_windows_count": sum(
            r["ic20_mean"] > 0 and r["ic60_mean"] > 0 and r["ic120_mean"] > 0
            for r in growth_rows
        ),
        "positive_growth_exposure_and_positive_all_three_windows_count": sum(
            r["growth_exposure"] > 0
            and r["ic20_mean"] > 0
            and r["ic60_mean"] > 0
            and r["ic120_mean"] > 0
            for r in growth_rows
        ),
    }

    summary = {
        "audit": audit,
        "category_summary": category_summary,
        "growth_style_state": style,
        "market_state_selected": {
            "fed_model": market["fed_model"],
            "returns": market["returns"],
            "turnover": market["turnover"],
            "index_indicators": market["index_indicators"],
            "industry": market["industry"],
        },
        "top_growth_like": growth_like[:30],
        "top_growth_category": growth_category[:30],
        "top_recent_ic_all": high_ic_all,
        "weak_growth_category": rejected_growth,
    }

    (OUT_DIR / "growth_analysis_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )
    with (OUT_DIR / "growth_factor_screen.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["growth_value_score"], reverse=True))


if __name__ == "__main__":
    main()
