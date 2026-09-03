#!/usr/bin/env python3
import json
import math
import statistics
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-03-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-03-31.json"
OUT = Path(__file__).resolve().with_name("value_factor_screen.json")


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def finite(x):
    return isinstance(x, (int, float)) and math.isfinite(x)


def median(values):
    vals = [v for v in values if finite(v)]
    return statistics.median(vals) if vals else None


def main():
    pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    asof = pack["asof_date"]

    rows = []
    for code, item in pack["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        expo = item.get("style_exposure", {})
        coverage = (item.get("latest_non_null") or 0) / max(item.get("n_symbols") or 1, 1)
        value_exposure = 0.5 * (expo.get("value_btop") or 0.0) + 0.5 * (expo.get("earnings_yield") or 0.0)
        quality_value = (
            max(expo.get("earnings_yield") or 0.0, 0.0)
            + max(expo.get("value_btop") or 0.0, 0.0)
            - max(expo.get("growth") or 0.0, 0.0) * 0.25
        )
        latest_date = item.get("last_observed_date")
        if latest_date and latest_date > asof:
            status = "future_leak_risk"
        else:
            status = item.get("status")
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "status": status,
            "last_observed_date": latest_date,
            "coverage": coverage,
            "value_exposure": value_exposure,
            "value_btop_exposure": expo.get("value_btop"),
            "earnings_yield_exposure": expo.get("earnings_yield"),
            "growth_exposure": expo.get("growth"),
            "size_exposure": expo.get("size"),
            "beta_exposure": expo.get("beta"),
            "ic_latest": ic.get("latest"),
            "ic20_mean": get(ic, ["windows", "20", "mean"]),
            "ic20_ir": get(ic, ["windows", "20", "ir"]),
            "ic60_mean": get(ic, ["windows", "60", "mean"]),
            "ic60_ir": get(ic, ["windows", "60", "ir"]),
            "ic120_mean": get(ic, ["windows", "120", "mean"]),
            "ic120_ir": get(ic, ["windows", "120", "ir"]),
            "top_dd20": get(dd, ["windows", "20", "group_top_relative_drawdown"]),
            "top_dd60": get(dd, ["windows", "60", "group_top_relative_drawdown"]),
            "top_dd120": get(dd, ["windows", "120", "group_top_relative_drawdown"]),
            "ls_dd20": get(dd, ["windows", "20", "long_short_drawdown"]),
            "ls_dd60": get(dd, ["windows", "60", "long_short_drawdown"]),
            "ls_dd120": get(dd, ["windows", "120", "long_short_drawdown"]),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
        }
        row["screen_score"] = (
            (row["ic20_mean"] or 0.0) * 1.8
            + (row["ic60_mean"] or 0.0) * 0.8
            + (row["ic120_mean"] or 0.0) * 0.5
            + value_exposure * 0.25
            + coverage * 0.03
            - abs(row["beta_exposure"] or 0.0) * 0.02
            + min(-(row["top_dd20"] or 0.0), 0.2) * -0.15
        )
        row["value_candidate_bucket"] = (
            item.get("category") == "value"
            or ((expo.get("value_btop") or 0.0) > 0.25 and (expo.get("earnings_yield") or 0.0) > 0.25)
        )
        row["quality_value_score"] = quality_value
        rows.append(row)

    value_rows = [r for r in rows if r["category"] == "value"]
    value_like_rows = [r for r in rows if r["value_candidate_bucket"]]
    liquid_ok_rows = [r for r in value_like_rows if r["coverage"] >= 0.85 and r["status"] == "ok"]
    top_ranked = sorted(liquid_ok_rows, key=lambda r: r["screen_score"], reverse=True)[:20]
    style_exposure_rank = sorted(rows, key=lambda r: r["value_exposure"], reverse=True)[:20]

    def simple_row(r):
        keys = [
            "factor",
            "display_name",
            "category",
            "coverage",
            "value_exposure",
            "value_btop_exposure",
            "earnings_yield_exposure",
            "growth_exposure",
            "beta_exposure",
            "ic20_mean",
            "ic20_ir",
            "ic60_mean",
            "ic120_mean",
            "top_dd20",
            "top_dd60",
            "screen_score",
        ]
        return {k: r.get(k) for k in keys}

    summary = {
        "asof_date": asof,
        "rebalance_date": pack["rebalance_date"],
        "resource_manifest_hash_in_file": manifest.get("resource_manifest_hash"),
        "feature_pack_hash": pack.get("feature_pack_hash"),
        "counts": {
            "all_factors": len(rows),
            "value_category": len(value_rows),
            "value_like": len(value_like_rows),
            "value_like_liquid_ok": len(liquid_ok_rows),
        },
        "value_category_medians": {
            "ic20_mean": median([r["ic20_mean"] for r in value_rows]),
            "ic60_mean": median([r["ic60_mean"] for r in value_rows]),
            "ic120_mean": median([r["ic120_mean"] for r in value_rows]),
            "coverage": median([r["coverage"] for r in value_rows]),
            "top_dd20": median([r["top_dd20"] for r in value_rows]),
            "top_dd60": median([r["top_dd60"] for r in value_rows]),
            "value_exposure": median([r["value_exposure"] for r in value_rows]),
        },
        "market_state": pack["market_state"],
        "style_value_state": pack["style_state"]["styles"]["value"],
        "top_value_screen": [simple_row(r) for r in top_ranked],
        "top_value_exposure": [simple_row(r) for r in style_exposure_rank],
        "negative_or_trap_candidates": [
            simple_row(r)
            for r in sorted(
                [r for r in value_rows if (r["ic20_mean"] or 0.0) < 0 or (r["top_dd20"] or 0.0) < -0.2 or r["coverage"] < 0.85],
                key=lambda r: ((r["ic20_mean"] or 0.0), r["top_dd20"] or 0.0),
            )[:20]
        ],
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
