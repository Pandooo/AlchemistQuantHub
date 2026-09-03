from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-08-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-08-30.json"
OUT_DIR = Path(__file__).resolve().parent


def _get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _safe_float(value, default=0.0):
    if value is None or value == "":
        return default
    return float(value)


def _standardize(records, key):
    vals = [_safe_float(r.get(key), 0.0) for r in records]
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / max(len(vals) - 1, 1)
    std = var ** 0.5
    if std == 0:
        for r in records:
            r[f"{key}_z"] = 0.0
        return
    for r, v in zip(records, vals):
        r[f"{key}_z"] = (v - mean) / std


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    records = []
    for code, item in feature["factor_summaries"].items():
        ic = item.get("analysis", {}).get("ic_series", {}).get("windows", {})
        dd = item.get("analysis", {}).get("drawdown", {}).get("windows", {})
        sx = item.get("style_exposure", {})
        rec = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "source_path": item.get("source_path"),
            "score_path": item.get("score_path"),
            "size_exposure": sx.get("size"),
            "beta_exposure": sx.get("beta"),
            "growth_exposure": sx.get("growth"),
            "value_btop_exposure": sx.get("value_btop"),
            "earnings_yield_exposure": sx.get("earnings_yield"),
            "ic20_mean": _get(ic, ["20", "mean"]),
            "ic60_mean": _get(ic, ["60", "mean"]),
            "ic120_mean": _get(ic, ["120", "mean"]),
            "ic20_ir": _get(ic, ["20", "ir"]),
            "ic60_ir": _get(ic, ["60", "ir"]),
            "ic120_ir": _get(ic, ["120", "ir"]),
            "dd20_top_rel": _get(dd, ["20", "group_top_relative_drawdown"]),
            "dd60_top_rel": _get(dd, ["60", "group_top_relative_drawdown"]),
            "dd120_top_rel": _get(dd, ["120", "group_top_relative_drawdown"]),
            "coverage20": _get(item, ["windows", "20", "coverage"]),
            "coverage60": _get(item, ["windows", "60", "coverage"]),
            "coverage120": _get(item, ["windows", "120", "coverage"]),
        }
        records.append(rec)

    for key in ["size_exposure", "ic20_mean", "ic60_mean", "ic120_mean", "dd60_top_rel"]:
        _standardize(records, key)

    defensive_categories = {"value", "profit", "volatility", "liquidity", "other"}
    for r in records:
        cat_bonus = 0.25 if r["category"] in defensive_categories else -0.15
        beta_penalty = -0.10 * max(_safe_float(r["beta_exposure"], 0.0), 0.0)
        r["large_cap_value_score"] = (
            0.30 * r["size_exposure_z"]
            + 0.15 * r["ic20_mean_z"]
            + 0.20 * r["ic60_mean_z"]
            + 0.20 * r["ic120_mean_z"]
            + 0.10 * r["dd60_top_rel_z"]
            + cat_bonus
            + beta_penalty
        )

    ranked = sorted(records, key=lambda x: x["large_cap_value_score"], reverse=True)
    size_positive = [
        r
        for r in ranked
        if _safe_float(r["size_exposure"]) > 0.10
        and _safe_float(r["ic60_mean"]) > 0
        and _safe_float(r["ic120_mean"]) > 0
    ]
    top_size = sorted(records, key=lambda x: _safe_float(x["size_exposure"]), reverse=True)[:25]
    pure_size = [r for r in records if r["category"] == "size"]

    fieldnames = [
        "factor",
        "display_name",
        "category",
        "large_cap_value_score",
        "size_exposure",
        "beta_exposure",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "dd20_top_rel",
        "dd60_top_rel",
        "dd120_top_rel",
        "coverage20",
        "coverage60",
        "coverage120",
        "source_path",
        "score_path",
    ]
    with (OUT_DIR / "large_cap_factor_screen.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in ranked:
            writer.writerow({k: r.get(k) for k in fieldnames})

    dossier = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "market_state": feature["market_state"],
        "large_cap_style_state": feature["style_state"]["styles"]["large_cap"],
        "resource_counts": {
            "manifest_resources": len(manifest["resources"]),
            "factor_summaries": len(feature["factor_summaries"]),
        },
        "top_large_cap_supportive": size_positive[:20],
        "top_size_exposure": top_size,
        "pure_size_factors": pure_size,
    }
    (OUT_DIR / "large_cap_dossier.json").write_text(
        json.dumps(dossier, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps({
        "screen_rows": len(ranked),
        "supportive_rows": len(size_positive),
        "top_supportive": [
            {
                "factor": r["factor"],
                "category": r["category"],
                "score": round(r["large_cap_value_score"], 4),
                "size": r["size_exposure"],
                "ic20": r["ic20_mean"],
                "ic60": r["ic60_mean"],
                "ic120": r["ic120_mean"],
                "dd60": r["dd60_top_rel"],
            }
            for r in size_positive[:10]
        ],
        "pure_size": [
            {
                "factor": r["factor"],
                "size": r["size_exposure"],
                "ic20": r["ic20_mean"],
                "ic60": r["ic60_mean"],
                "ic120": r["ic120_mean"],
            }
            for r in pure_size
        ],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
