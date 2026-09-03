import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-01-31.json"
OUT_DIR = Path(__file__).resolve().parent


def metric(summary, path, default=None):
    cur = summary
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def read_json(path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def score_factor(name, summary):
    size = metric(summary, ["style_exposure", "size"])
    beta = metric(summary, ["style_exposure", "beta"])
    value = metric(summary, ["style_exposure", "value_btop"])
    earn = metric(summary, ["style_exposure", "earnings_yield"])
    growth = metric(summary, ["style_exposure", "growth"])
    ic20 = metric(summary, ["analysis", "ic_series", "windows", "20", "mean"])
    ic60 = metric(summary, ["analysis", "ic_series", "windows", "60", "mean"])
    ic120 = metric(summary, ["analysis", "ic_series", "windows", "120", "mean"])
    ir20 = metric(summary, ["analysis", "ic_series", "windows", "20", "ir"])
    ir60 = metric(summary, ["analysis", "ic_series", "windows", "60", "ir"])
    dd20 = metric(summary, ["analysis", "drawdown", "windows", "20", "group_top_relative_drawdown"])
    dd60 = metric(summary, ["analysis", "drawdown", "windows", "60", "group_top_relative_drawdown"])
    coverage20 = metric(summary, ["windows", "20", "coverage"])
    latest_non_null = metric(summary, ["latest_non_null"])
    status = summary.get("status")
    category = summary.get("category")

    vals = [v for v in [ic20, ic60, ic120] if isinstance(v, (int, float))]
    avg_ic = sum(vals) / len(vals) if vals else None
    recent_ic = None
    if isinstance(ic20, (int, float)) and isinstance(ic60, (int, float)):
        recent_ic = (ic20 + ic60) / 2

    score = None
    if isinstance(size, (int, float)):
        score = size
        if isinstance(avg_ic, (int, float)):
            score += 1.5 * avg_ic
        if isinstance(recent_ic, (int, float)):
            score += recent_ic
        if isinstance(dd20, (int, float)):
            score += max(dd20, -0.30)

    return {
        "factor": name,
        "display_name": summary.get("display_name"),
        "category": category,
        "status": status,
        "latest_non_null": latest_non_null,
        "coverage20": coverage20,
        "size_exposure": size,
        "beta_exposure": beta,
        "value_btop_exposure": value,
        "earnings_yield_exposure": earn,
        "growth_exposure": growth,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "dd20_top_rel": dd20,
        "dd60_top_rel": dd60,
        "large_cap_value_score": score,
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
    }


def main():
    fp = read_json(FEATURE_PACK)
    manifest = read_json(RESOURCE_MANIFEST)
    rows = [score_factor(name, summary) for name, summary in fp["factor_summaries"].items()]
    ok_rows = [r for r in rows if r["status"] == "ok" and r["latest_non_null"] == 800]

    by_size = sorted(
        [r for r in ok_rows if isinstance(r["size_exposure"], (int, float))],
        key=lambda r: r["size_exposure"],
        reverse=True,
    )
    by_quality_large = sorted(
        [
            r for r in by_size
            if r["size_exposure"] > 0.20
            and isinstance(r["ic60_mean"], (int, float))
            and r["ic60_mean"] > 0
            and isinstance(r["dd20_top_rel"], (int, float))
            and r["dd20_top_rel"] > -0.12
        ],
        key=lambda r: (r["large_cap_value_score"] if r["large_cap_value_score"] is not None else -999),
        reverse=True,
    )
    by_size_negative_ic = [
        r for r in by_size[:60]
        if isinstance(r["ic60_mean"], (int, float)) and r["ic60_mean"] < 0
    ]
    high_size_low_purity = [
        r for r in by_size[:80]
        if abs(r.get("value_btop_exposure") or 0) > 0.35 or abs(r.get("growth_exposure") or 0) > 0.35
    ]

    category_size = {}
    for r in ok_rows:
        cat = r["category"] or "unknown"
        category_size.setdefault(cat, []).append(r["size_exposure"])
    category_summary = {
        cat: {
            "count": len(vals),
            "mean_size_exposure": sum(vals) / len(vals),
            "top_size_exposure": max(vals),
            "bottom_size_exposure": min(vals),
        }
        for cat, vals in category_size.items()
        if vals
    }

    resources = manifest["resources"]
    factor_standards = {
        r["name"]: r for r in resources
        if r.get("source_type") == "factor_standard"
    }

    selected_names = [
        "SM_MKT_CAP",
        "LN_TOTAL_MKTCAP",
        "LN_FLOAT_MKTCAP",
        "BP_MRQ",
        "DIVIDEND_RATE",
        "ROE_RANK_STB_3Y",
        "VOL_1Y_STD",
        "TURNOVER_1M",
        "ABCM_V3_LONG",
        "MOM_1M",
        "UMR_1M",
    ]
    selected = {
        name: rows_by_name
        for name in selected_names
        for rows_by_name in rows
        if rows_by_name["factor"] == name
    }

    output = {
        "feature_pack_hash": fp["feature_pack_hash"],
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "market_state": fp["market_state"],
        "large_cap_style_state": fp["style_state"]["styles"]["large_cap"],
        "factor_pool": fp["factor_pool"],
        "top_by_size_exposure": by_size[:30],
        "top_quality_large_cap_candidates": by_quality_large[:30],
        "high_size_negative_recent_ic": by_size_negative_ic[:20],
        "high_size_low_purity": high_size_low_purity[:20],
        "category_size_summary": category_summary,
        "selected_factor_snapshots": selected,
        "resource_factor_standard_paths": {
            name: factor_standards[name]["source_path"]
            for name in selected
            if name in factor_standards
        },
    }

    out_path = OUT_DIR / "large_cap_analysis_summary.json"
    out_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(out_path)


if __name__ == "__main__":
    main()
