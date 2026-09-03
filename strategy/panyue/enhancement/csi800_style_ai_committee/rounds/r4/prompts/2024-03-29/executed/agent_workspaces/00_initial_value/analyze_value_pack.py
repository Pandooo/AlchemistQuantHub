import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-03-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-03-29.json"
OUT = Path(__file__).with_name("value_research_summary.json")


def win(d, name, field, default=None):
    return (((d or {}).get("windows") or {}).get(str(name)) or {}).get(field, default)


def factor_row(code, item, resource_by_name):
    analysis = item.get("analysis") or {}
    ic = analysis.get("ic_series") or {}
    dd = analysis.get("drawdown") or {}
    style = item.get("style_exposure") or {}
    resource = resource_by_name.get((code, "factor_standard"), {})
    return {
        "factor": code,
        "category": item.get("category"),
        "display_name": item.get("display_name"),
        "last_observed_date": item.get("last_observed_date"),
        "latest_non_null": item.get("latest_non_null"),
        "n_symbols": item.get("n_symbols"),
        "source_path": item.get("source_path") or resource.get("source_path"),
        "lifecycle_state": resource.get("lifecycle_state"),
        "ic_latest": ic.get("latest"),
        "ic20_mean": win(ic, 20, "mean"),
        "ic20_ir": win(ic, 20, "ir"),
        "ic60_mean": win(ic, 60, "mean"),
        "ic60_ir": win(ic, 60, "ir"),
        "ic120_mean": win(ic, 120, "mean"),
        "ic120_ir": win(ic, 120, "ir"),
        "dd20_top_rel": win(dd, 20, "group_top_relative_drawdown"),
        "dd60_top_rel": win(dd, 60, "group_top_relative_drawdown"),
        "dd120_top_rel": win(dd, 120, "group_top_relative_drawdown"),
        "exp_btop": style.get("value_btop"),
        "exp_earnings_yield": style.get("earnings_yield"),
        "exp_growth": style.get("growth"),
        "exp_size": style.get("size"),
        "exp_beta": style.get("beta"),
        "coverage20": win(item, 20, "coverage"),
        "coverage60": win(item, 60, "coverage"),
        "coverage120": win(item, 120, "coverage"),
    }


def score_candidate(row):
    # Heuristic for value judgment only. Optimization/correlation is left to deterministic diagnostics.
    score = 0.0
    for key, weight in [
        ("ic20_mean", 2.0),
        ("ic60_mean", 2.0),
        ("ic120_mean", 1.0),
        ("ic20_ir", 0.35),
        ("ic60_ir", 0.45),
        ("ic120_ir", 0.25),
        ("exp_btop", 0.45),
        ("exp_earnings_yield", 0.45),
    ]:
        val = row.get(key)
        if isinstance(val, (int, float)):
            score += weight * val
    # Penalize recent drawdown and stale/incomplete coverage.
    for key, weight in [("dd20_top_rel", 0.8), ("dd60_top_rel", 0.5), ("dd120_top_rel", 0.25)]:
        val = row.get(key)
        if isinstance(val, (int, float)):
            score += weight * val
    if row.get("last_observed_date") != "2024-03-28":
        score -= 0.25
    if (row.get("coverage20") or 0) < 0.98:
        score -= 0.15
    if row.get("lifecycle_state") not in (None, "registered"):
        score -= 1.0
    return score


def compact(row):
    keys = [
        "factor",
        "category",
        "display_name",
        "last_observed_date",
        "source_path",
        "ic_latest",
        "ic20_mean",
        "ic20_ir",
        "ic60_mean",
        "ic60_ir",
        "ic120_mean",
        "ic120_ir",
        "dd20_top_rel",
        "dd60_top_rel",
        "dd120_top_rel",
        "exp_btop",
        "exp_earnings_yield",
        "exp_growth",
        "exp_size",
        "exp_beta",
        "coverage20",
        "score",
    ]
    out = {}
    for key in keys:
        val = row.get(key)
        if isinstance(val, float):
            out[key] = round(val, 6)
        else:
            out[key] = val
    return out


def main():
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    resource_by_name = {(r.get("name"), r.get("source_type")): r for r in manifest.get("resources", [])}
    factors = {
        code: factor_row(code, item, resource_by_name)
        for code, item in (feature.get("factor_summaries") or {}).items()
    }
    for row in factors.values():
        row["score"] = score_candidate(row)

    value_codes = [code for code, row in factors.items() if row.get("category") == "value"]
    quality_value_codes = [
        code
        for code, row in factors.items()
        if row.get("category") in {"value", "profit", "other"}
        and (row.get("exp_btop") or 0) > 0.05
        and (row.get("exp_earnings_yield") or 0) > 0.02
        and row.get("last_observed_date") == "2024-03-28"
    ]
    positive_value_ic = [
        row
        for row in factors.values()
        if row.get("category") == "value"
        and (row.get("ic20_mean") or -1) > 0
        and (row.get("ic60_mean") or -1) > 0
        and (row.get("ic120_mean") or -1) > 0
        and row.get("last_observed_date") == "2024-03-28"
    ]
    value_traps = [
        row
        for row in factors.values()
        if row.get("category") == "value"
        and (
            (row.get("ic20_mean") is not None and row["ic20_mean"] < 0)
            or (row.get("dd20_top_rel") is not None and row["dd20_top_rel"] < -0.12)
            or row.get("last_observed_date") != "2024-03-28"
        )
    ]
    broad_ranked = sorted(
        (row for row in factors.values() if row.get("last_observed_date") == "2024-03-28"),
        key=lambda r: r["score"],
        reverse=True,
    )

    output = {
        "asof_date": feature.get("asof_date"),
        "rebalance_date": feature.get("rebalance_date"),
        "market_state": feature.get("market_state"),
        "style_value_state": ((feature.get("style_state") or {}).get("styles") or {}).get("value"),
        "factor_pool": feature.get("factor_pool"),
        "resource_counts": {
            "manifest_resources": len(manifest.get("resources", [])),
            "factor_summaries": len(factors),
            "value_category_count": len(value_codes),
            "quality_value_count": len(quality_value_codes),
            "positive_value_ic_count": len(positive_value_ic),
            "value_trap_count": len(value_traps),
        },
        "value_category_ranked": [compact(row) for row in sorted((factors[c] for c in value_codes), key=lambda r: r["score"], reverse=True)],
        "quality_value_ranked": [compact(factors[c]) for c in sorted(quality_value_codes, key=lambda c: factors[c]["score"], reverse=True)[:25]],
        "broad_top_ranked": [compact(row) for row in broad_ranked[:30]],
        "value_traps_or_rejects": [compact(row) for row in sorted(value_traps, key=lambda r: r["score"])[:25]],
        "stale_or_incomplete": [
            compact(row)
            for row in factors.values()
            if row.get("last_observed_date") != "2024-03-28" or (row.get("coverage20") or 0) < 0.98
        ],
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
