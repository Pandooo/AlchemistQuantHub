import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
PACK_PATH = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-03-29.json"
MANIFEST_PATH = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-03-29.json"
OUT_PATH = Path(__file__).with_name("small_cap_analysis_summary.json")


def get_nested(obj, path, default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def score_factor(code, summary):
    analysis = summary.get("analysis") or {}
    ic = get_nested(analysis, ["ic_series", "windows"], {})
    drawdown = get_nested(analysis, ["drawdown", "windows"], {})
    style = summary.get("style_exposure") or {}
    coverage20 = get_nested(summary, ["windows", "20", "coverage"], 0) or 0
    latest_non_null = summary.get("latest_non_null") or 0
    ic20 = get_nested(ic, ["20", "mean"], None)
    ic60 = get_nested(ic, ["60", "mean"], None)
    ir20 = get_nested(ic, ["20", "ir"], None)
    ir60 = get_nested(ic, ["60", "ir"], None)
    dd20 = get_nested(drawdown, ["20", "group_top_relative_drawdown"], None)
    dd60 = get_nested(drawdown, ["60", "group_top_relative_drawdown"], None)
    size_exp = style.get("size")
    beta_exp = style.get("beta")
    ey_exp = style.get("earnings_yield")
    btop_exp = style.get("value_btop")
    growth_exp = style.get("growth")

    usable = (
        summary.get("status") == "ok"
        and latest_non_null >= 760
        and coverage20 >= 0.95
        and ic20 is not None
        and ic60 is not None
        and size_exp is not None
    )
    if not usable:
        return None

    # CNE5 size is a large-cap direction. Smaller or negative size exposure is closer
    # to the small-cap mandate, but extreme micro-liquidity and beta risk are penalized.
    small_cap_alignment = max(0.0, min(1.0, (0.20 - size_exp) / 0.70))
    ic_quality = max(0.0, (ic20 + ic60) / 2.0)
    ir_quality = max(0.0, ((ir20 or 0) + (ir60 or 0)) / 2.0)
    dd_penalty = abs(min(dd20 or 0, dd60 or 0))
    beta_penalty = max(0.0, (beta_exp or 0) - 0.20) + max(0.0, -0.65 - (beta_exp or 0)) * 0.5
    val_anchor = max(0.0, (ey_exp or 0)) * 0.10 + max(0.0, (btop_exp or 0)) * 0.05
    score = (
        0.35 * small_cap_alignment
        + 1.05 * ic_quality
        + 0.10 * ir_quality
        + val_anchor
        - 0.45 * dd_penalty
        - 0.10 * beta_penalty
    )
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "small_cap_alignment": small_cap_alignment,
        "score": score,
        "ic20": ic20,
        "ic60": ic60,
        "ir20": ir20,
        "ir60": ir60,
        "drawdown20": dd20,
        "drawdown60": dd60,
        "size_exposure": size_exp,
        "beta_exposure": beta_exp,
        "earnings_yield_exposure": ey_exp,
        "value_btop_exposure": btop_exp,
        "growth_exposure": growth_exp,
        "coverage20": coverage20,
        "latest_non_null": latest_non_null,
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }


def main():
    pack = json.loads(PACK_PATH.read_text())
    manifest = json.loads(MANIFEST_PATH.read_text())

    scored = []
    rejected_missing = []
    for code, summary in pack["factor_summaries"].items():
        row = score_factor(code, summary)
        if row is None:
            rejected_missing.append(code)
        else:
            scored.append(row)

    by_score = sorted(scored, key=lambda r: r["score"], reverse=True)
    by_small = sorted(scored, key=lambda r: (r["size_exposure"], -r["score"]))
    small_positive = [
        r for r in scored
        if r["size_exposure"] <= 0.20
        and r["ic20"] > 0
        and r["ic60"] > 0
        and r["drawdown20"] is not None
        and r["drawdown20"] > -0.12
    ]
    small_positive = sorted(small_positive, key=lambda r: r["score"], reverse=True)

    categories = {}
    for r in scored:
        categories.setdefault(r["category"], []).append(r)
    category_summary = {}
    for cat, rows in categories.items():
        category_summary[cat] = {
            "count": len(rows),
            "median_size_exposure": sorted(x["size_exposure"] for x in rows)[len(rows) // 2],
            "top_by_score": [x["factor"] for x in sorted(rows, key=lambda z: z["score"], reverse=True)[:8]],
        }

    resources_by_type = {}
    for resource in manifest["resources"]:
        resources_by_type.setdefault(resource["source_type"], 0)
        resources_by_type[resource["source_type"]] += 1

    out = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "universe": pack["universe"],
        "factor_pool": pack["factor_pool"],
        "market_state": {
            "benchmark_returns": pack["market_state"]["returns"]["benchmark"],
            "turnover": pack["market_state"]["turnover"],
            "fed_model": pack["market_state"]["fed_model"],
            "index_indicator_percentiles": {
                k: v.get("percentile_5y")
                for k, v in pack["market_state"]["index_indicators"].items()
                if isinstance(v, dict)
            },
        },
        "small_cap_style_state": pack["style_state"]["styles"]["small_cap"],
        "large_cap_style_state": pack["style_state"]["styles"]["large_cap"],
        "candidate_tables": {
            "top_by_composite_score": by_score[:30],
            "most_negative_size_exposure": by_small[:30],
            "small_positive_screen": small_positive[:40],
        },
        "category_summary": category_summary,
        "resource_counts_by_type": resources_by_type,
        "rejected_missing_or_unusable_count": len(rejected_missing),
        "rejected_missing_or_unusable_sample": rejected_missing[:30],
    }
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({
        "out_path": str(OUT_PATH.relative_to(ROOT)),
        "top_by_composite_score": [r["factor"] for r in by_score[:10]],
        "small_positive_screen": [r["factor"] for r in small_positive[:15]],
        "most_negative_size_exposure": [r["factor"] for r in by_small[:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
