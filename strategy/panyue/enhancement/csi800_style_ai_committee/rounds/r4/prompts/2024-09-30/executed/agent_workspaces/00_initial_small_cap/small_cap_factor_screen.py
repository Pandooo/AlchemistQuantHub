import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-09-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-09-30.json"
OUT = Path(__file__).with_name("small_cap_factor_screen.json")


def get_nested(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def metric(summary, window, key):
    return get_nested(summary, ["analysis", "ic_series", "windows", str(window), key])


def drawdown(summary, window, key):
    return get_nested(summary, ["analysis", "drawdown", "windows", str(window), key])


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())
    rows = []
    for code, summary in feature_pack["factor_summaries"].items():
        size = get_nested(summary, ["style_exposure", "size"])
        if size is None:
            continue
        ic20 = metric(summary, 20, "mean")
        ic60 = metric(summary, 60, "mean")
        ic120 = metric(summary, 120, "mean")
        ir20 = metric(summary, 20, "ir")
        ir60 = metric(summary, 60, "ir")
        ir120 = metric(summary, 120, "ir")
        dd20 = drawdown(summary, 20, "group_top_relative_drawdown")
        dd60 = drawdown(summary, 60, "group_top_relative_drawdown")
        coverage20 = get_nested(summary, ["windows", "20", "coverage"])
        coverage60 = get_nested(summary, ["windows", "60", "coverage"])
        coverage120 = get_nested(summary, ["windows", "120", "coverage"])
        beta = get_nested(summary, ["style_exposure", "beta"])
        value_btop = get_nested(summary, ["style_exposure", "value_btop"])
        growth = get_nested(summary, ["style_exposure", "growth"])
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "status": summary.get("status"),
                "latest_non_null": summary.get("latest_non_null"),
                "n_symbols": summary.get("n_symbols"),
                "coverage20": coverage20,
                "coverage60": coverage60,
                "coverage120": coverage120,
                "size_exposure": size,
                "small_cap_exposure": -size,
                "beta_exposure": beta,
                "value_btop_exposure": value_btop,
                "growth_exposure": growth,
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "top_relative_dd20": dd20,
                "top_relative_dd60": dd60,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )

    def ok_coverage(row):
        return min(row.get("coverage20") or 0, row.get("coverage60") or 0, row.get("coverage120") or 0) >= 0.85

    small_aligned = [r for r in rows if r["size_exposure"] <= -0.15 and ok_coverage(r)]
    small_aligned.sort(
        key=lambda r: (
            (r["ic20_mean"] or -9) + 0.75 * (r["ic60_mean"] or -9) + 0.25 * (r["ic120_mean"] or -9),
            r["small_cap_exposure"],
        ),
        reverse=True,
    )

    defensive_small = [
        r
        for r in rows
        if r["size_exposure"] <= -0.10
        and ok_coverage(r)
        and (r["top_relative_dd20"] is None or r["top_relative_dd20"] > -0.20)
        and (r["top_relative_dd60"] is None or r["top_relative_dd60"] > -0.25)
    ]
    defensive_small.sort(
        key=lambda r: (
            (r["ic60_mean"] or -9) + 0.5 * (r["ic20_mean"] or -9),
            -(abs(r["beta_exposure"] or 0)),
        ),
        reverse=True,
    )

    recent_ic_leaders = [r for r in rows if ok_coverage(r)]
    recent_ic_leaders.sort(key=lambda r: (r["ic20_mean"] or -9, r["ic60_mean"] or -9), reverse=True)

    crowded_or_tail_risk = [
        r
        for r in rows
        if r["size_exposure"] <= -0.15
        and ((r["ic20_mean"] or 0) < -0.10 or (r["top_relative_dd20"] or 0) < -0.25)
    ]
    crowded_or_tail_risk.sort(key=lambda r: (r["ic20_mean"] or 0, r["top_relative_dd20"] or 0))

    market = feature_pack["market_state"]
    small_style = feature_pack["style_state"]["styles"]["small_cap"]["inputs"]["size"]
    audit = {
        "feature_pack_hash": feature_pack.get("feature_pack_hash"),
        "manifest_hash_in_file": manifest.get("resource_manifest_hash"),
        "manifest_hash_resource_count": len(manifest.get("resources", [])),
        "manifest_max_dates": sorted({r.get("max_observed_date") for r in manifest.get("resources", []) if r.get("max_observed_date")}),
        "asof_date": feature_pack.get("asof_date"),
        "rebalance_date": feature_pack.get("rebalance_date"),
    }
    result = {
        "audit": audit,
        "market_snapshot": {
            "benchmark_return_windows": market["returns"]["benchmark"]["return_windows"],
            "benchmark_vol_windows": market["returns"]["benchmark"]["vol_windows"],
            "fed_spread": market["fed_model"].get("fed_spread"),
            "rf_percentile_5y": market["fed_model"].get("rf_percentile_5y"),
            "turnover_median_percentile_2y": market["turnover"].get("median_turnover_percentile_2y"),
            "turnover_latest_median": market["turnover"]["latest_cross_section"].get("median"),
            "small_size_mean": small_style["latest_cross_section"].get("mean"),
            "small_size_median": small_style["latest_cross_section"].get("median"),
            "size_mean_percentile_1y": small_style.get("cross_section_mean_percentile_1y"),
            "benchmark_weighted_size": small_style.get("benchmark_weighted_mean"),
        },
        "top_small_aligned": small_aligned[:20],
        "defensive_small": defensive_small[:20],
        "recent_ic_leaders": recent_ic_leaders[:20],
        "small_tail_risk": crowded_or_tail_risk[:20],
        "negative_size_extremes": sorted(rows, key=lambda r: r["size_exposure"])[:20],
        "positive_size_extremes": sorted(rows, key=lambda r: r["size_exposure"], reverse=True)[:20],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
