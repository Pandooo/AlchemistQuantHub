import json
from pathlib import Path


ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "strategy").is_dir() and (parent / "quant_core").is_dir()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-11-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-11-28.json"
OUT_DIR = Path(__file__).resolve().parent


def window_metric(summary, section, window, field):
    return (((summary.get("analysis") or {}).get(section) or {}).get("windows") or {}).get(window, {}).get(field)


def float_or_none(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    rows = []
    data_gaps = []
    for code, summary in feature_pack["factor_summaries"].items():
        exposure = summary.get("style_exposure") or {}
        ic20 = float_or_none(window_metric(summary, "ic_series", "20", "mean"))
        ic60 = float_or_none(window_metric(summary, "ic_series", "60", "mean"))
        ic120 = float_or_none(window_metric(summary, "ic_series", "120", "mean"))
        latest_ic = float_or_none(((summary.get("analysis") or {}).get("ic_series") or {}).get("latest"))
        dd20 = float_or_none(window_metric(summary, "drawdown", "20", "group_top_relative_drawdown"))
        dd120_ls = float_or_none(window_metric(summary, "drawdown", "120", "long_short_drawdown"))
        size_exp = float_or_none(exposure.get("size"))
        beta_exp = float_or_none(exposure.get("beta"))
        coverage = summary.get("latest_non_null")
        if size_exp is None or ic20 is None or ic60 is None or ic120 is None or coverage in (None, 0):
            data_gaps.append(
                {
                    "factor": code,
                    "category": summary.get("category"),
                    "missing": {
                        "size_exposure": size_exp is None,
                        "ic20": ic20 is None,
                        "ic60": ic60 is None,
                        "ic120": ic120 is None,
                        "latest_non_null": coverage,
                    },
                }
            )
            continue
        stability = sum(1 for value in (ic20, ic60, ic120) if value > 0)
        recent_penalty = 1 if latest_ic is not None and latest_ic < 0 else 0
        dd_penalty = abs(dd20 or 0.0)
        # Heuristic screening score for research triage only; not a portfolio weight.
        small_cap_score = (-size_exp) * 0.35 + ic20 * 0.25 + ic60 * 0.2 + ic120 * 0.15 - dd_penalty * 0.05 - recent_penalty * 0.03
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "last_observed_date": summary.get("last_observed_date"),
                "latest_non_null": coverage,
                "size_exposure": size_exp,
                "beta_exposure": beta_exp,
                "growth_exposure": float_or_none(exposure.get("growth")),
                "earnings_yield_exposure": float_or_none(exposure.get("earnings_yield")),
                "value_btop_exposure": float_or_none(exposure.get("value_btop")),
                "latest_ic": latest_ic,
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "positive_ic_windows": stability,
                "top_relative_dd20": dd20,
                "long_short_dd120": dd120_ls,
                "small_cap_triage_score": small_cap_score,
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )

    negative_size = [r for r in rows if r["size_exposure"] < -0.1]
    robust_negative_size = [
        r
        for r in negative_size
        if r["ic20_mean"] > 0 and r["ic60_mean"] > 0 and r["latest_non_null"] >= 790
    ]
    pure_size = [r for r in rows if r["category"] == "size"]
    top_by_score = sorted(negative_size, key=lambda r: r["small_cap_triage_score"], reverse=True)[:30]
    top_recent_ic = sorted(negative_size, key=lambda r: r["ic20_mean"], reverse=True)[:30]
    top_stable = sorted(
        [r for r in negative_size if r["positive_ic_windows"] >= 2],
        key=lambda r: (r["positive_ic_windows"], r["ic60_mean"], r["ic20_mean"]),
        reverse=True,
    )[:30]

    summary = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "factor_count": len(feature_pack["factor_summaries"]),
        "resource_count": len(manifest["resources"]),
        "small_cap_state": feature_pack["style_state"]["styles"]["small_cap"]["inputs"]["size"],
        "market_state": feature_pack["market_state"],
        "counts": {
            "usable_rows": len(rows),
            "negative_size_exposure_lt_minus_0_1": len(negative_size),
            "robust_negative_size_ic20_ic60_positive": len(robust_negative_size),
            "data_gap_rows": len(data_gaps),
        },
        "pure_size_factors": pure_size,
        "top_by_small_cap_triage_score": top_by_score,
        "top_negative_size_recent_ic": top_recent_ic,
        "top_stable_negative_size": top_stable,
        "data_gaps_head": data_gaps[:80],
    }

    (OUT_DIR / "small_cap_factor_rankings.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({
        "out": str(OUT_DIR / "small_cap_factor_rankings.json"),
        "counts": summary["counts"],
        "top_by_score": [r["factor"] for r in top_by_score[:10]],
        "top_stable": [r["factor"] for r in top_stable[:10]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
