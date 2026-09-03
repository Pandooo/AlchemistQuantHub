import json
from pathlib import Path


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "pyproject.toml").exists())
PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-09-30.json"
OUT = Path(__file__).with_name("value_analysis_summary.json")


def get(d, path, default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def w(summary, window, metric):
    return get(summary, ["analysis", "ic_series", "windows", str(window), metric])


def dd(summary, window, metric):
    return get(summary, ["analysis", "drawdown", "windows", str(window), metric])


def exposure(summary, key):
    return get(summary, ["style_exposure", key])


def score_factor(code, summary):
    ey = exposure(summary, "earnings_yield")
    btop = exposure(summary, "value_btop")
    beta = exposure(summary, "beta")
    growth = exposure(summary, "growth")
    size = exposure(summary, "size")
    ic20 = w(summary, 20, "mean")
    ic60 = w(summary, 60, "mean")
    ic120 = w(summary, 120, "mean")
    ir20 = w(summary, 20, "ir")
    ir60 = w(summary, 60, "ir")
    ir120 = w(summary, 120, "ir")
    lsd60 = dd(summary, 60, "long_short_drawdown")
    ltd60 = dd(summary, 60, "group_top_relative_drawdown")
    coverage20 = get(summary, ["windows", "20", "coverage"])
    latest_non_null = summary.get("latest_non_null")
    n_symbols = summary.get("n_symbols")
    value_affinity = None
    vals = [x for x in (ey, btop) if isinstance(x, (int, float))]
    if vals:
        value_affinity = sum(vals) / len(vals)
    defensiveness = 0
    if isinstance(beta, (int, float)):
        defensiveness += -beta
    if isinstance(size, (int, float)):
        defensiveness += 0.15 * size
    if isinstance(growth, (int, float)):
        defensiveness += -0.1 * growth
    recent_penalty = 0
    if isinstance(ic20, (int, float)) and ic20 < 0:
        recent_penalty += min(abs(ic20), 0.25)
    if isinstance(lsd60, (int, float)):
        recent_penalty += max(0, abs(lsd60) - 0.12)
    quality = 0
    for val in (ic60, ic120):
        if isinstance(val, (int, float)):
            quality += val
    if isinstance(value_affinity, (int, float)):
        quality += value_affinity * 0.15
    quality += defensiveness * 0.04
    quality -= recent_penalty * 0.5
    return {
        "factor_code": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": latest_non_null,
        "coverage20": coverage20,
        "value_affinity": value_affinity,
        "earnings_yield_exp": ey,
        "value_btop_exp": btop,
        "beta_exp": beta,
        "growth_exp": growth,
        "size_exp": size,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "ls_drawdown60": lsd60,
        "top_rel_drawdown60": ltd60,
        "score_for_review": quality,
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
        "coverage_ratio_latest": latest_non_null / n_symbols if latest_non_null and n_symbols else None,
    }


def top_rows(rows, key, n=20, reverse=True):
    return sorted(
        [r for r in rows if isinstance(r.get(key), (int, float))],
        key=lambda r: r[key],
        reverse=reverse,
    )[:n]


def main():
    pack = json.loads(PACK.read_text())
    manifest = json.loads(MANIFEST.read_text())
    rows = [score_factor(code, summary) for code, summary in pack["factor_summaries"].items()]
    value_rows = [r for r in rows if r["category"] == "value"]
    value_like = [r for r in rows if (r.get("value_affinity") is not None and r["value_affinity"] >= 0.25)]
    recent_positive = [r for r in rows if isinstance(r.get("ic20_mean"), (int, float)) and r["ic20_mean"] > 0]
    rejected_recent_value = [
        r for r in value_rows
        if isinstance(r.get("ic20_mean"), (int, float)) and r["ic20_mean"] < -0.08
    ]
    matrix_resources = [r for r in manifest["resources"] if r.get("source_type") == "matrix"]
    factor_resources = [r for r in manifest["resources"] if r.get("source_type") == "factor_cache"]
    out = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "market_state": pack["market_state"],
        "style_state_value": pack["style_state"]["styles"]["value"],
        "factor_pool": pack["factor_pool"],
        "resource_counts": {
            "matrix": len(matrix_resources),
            "factor_cache": len(factor_resources),
            "total": len(manifest["resources"]),
        },
        "matrix_metadata_paths": [r.get("metadata_md") for r in matrix_resources],
        "top_value_category_by_review_score": top_rows(value_rows, "score_for_review", 25),
        "top_all_value_affinity": top_rows(value_like, "value_affinity", 25),
        "top_recent_positive_ic": top_rows(recent_positive, "ic20_mean", 25),
        "recent_negative_value_factors": sorted(rejected_recent_value, key=lambda r: r["ic20_mean"])[:25],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()
