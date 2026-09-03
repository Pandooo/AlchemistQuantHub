import json
import math
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUT = Path(__file__).with_name("growth_initial_analysis.json")


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def get_window(factor, block, field, window):
    try:
        value = factor["analysis"][block]["windows"][str(window)][field]
    except Exception:
        return None
    return value if finite(value) else None


def get_drawdown(factor, field, window):
    try:
        value = factor["analysis"]["drawdown"]["windows"][str(window)][field]
    except Exception:
        return None
    return value if finite(value) else None


def score_factor(factor):
    ic20 = get_window(factor, "ic_series", "mean", 20)
    ic60 = get_window(factor, "ic_series", "mean", 60)
    ic120 = get_window(factor, "ic_series", "mean", 120)
    ir60 = get_window(factor, "ic_series", "ir", 60)
    grow_exp = factor.get("style_exposure", {}).get("growth")
    cov20 = factor.get("windows", {}).get("20", {}).get("coverage")
    dd60 = get_drawdown(factor, "group_top_relative_drawdown", 60)
    latest_std = factor.get("latest_std")
    score = 0.0
    for weight, value in [(0.35, ic20), (0.30, ic60), (0.20, ic120), (0.10, ir60), (0.05, grow_exp)]:
        if finite(value):
            score += weight * value
    if finite(cov20) and cov20 < 0.80:
        score -= (0.80 - cov20) * 0.15
    if finite(latest_std) and latest_std == 0:
        score -= 0.10
    if finite(dd60) and dd60 < -0.45:
        score -= 0.03
    return score


def brief_factor(name, factor):
    return {
        "factor": name,
        "display_name": factor.get("display_name"),
        "category": factor.get("category"),
        "latest_non_null": factor.get("latest_non_null"),
        "latest_std": factor.get("latest_std"),
        "coverage_20": factor.get("windows", {}).get("20", {}).get("coverage"),
        "coverage_60": factor.get("windows", {}).get("60", {}).get("coverage"),
        "style_exposure": factor.get("style_exposure"),
        "ic_mean_20": get_window(factor, "ic_series", "mean", 20),
        "ic_mean_60": get_window(factor, "ic_series", "mean", 60),
        "ic_mean_120": get_window(factor, "ic_series", "mean", 120),
        "ic_ir_20": get_window(factor, "ic_series", "ir", 20),
        "ic_ir_60": get_window(factor, "ic_series", "ir", 60),
        "ic_ir_120": get_window(factor, "ic_series", "ir", 120),
        "latest_ic": factor.get("analysis", {}).get("ic_series", {}).get("latest"),
        "top_relative_drawdown_20": get_drawdown(factor, "group_top_relative_drawdown", 20),
        "top_relative_drawdown_60": get_drawdown(factor, "group_top_relative_drawdown", 60),
        "top_relative_drawdown_120": get_drawdown(factor, "group_top_relative_drawdown", 120),
        "composite_score": score_factor(factor),
        "score_path": factor.get("score_path"),
        "source_path": factor.get("source_path"),
    }


def category_stats(factors):
    buckets = defaultdict(list)
    for name, factor in factors.items():
        buckets[factor.get("category", "unknown")].append((name, factor))
    rows = {}
    for category, items in buckets.items():
        def vals(field, window):
            data = [get_window(f, "ic_series", field, window) for _, f in items]
            return [x for x in data if finite(x)]
        def mean(xs):
            return sum(xs) / len(xs) if xs else None
        rows[category] = {
            "count": len(items),
            "ic_mean_20_avg": mean(vals("mean", 20)),
            "ic_mean_60_avg": mean(vals("mean", 60)),
            "ic_mean_120_avg": mean(vals("mean", 120)),
            "positive_ic_share_20": mean([1.0 if x > 0 else 0.0 for x in vals("mean", 20)]),
            "positive_ic_share_60": mean([1.0 if x > 0 else 0.0 for x in vals("mean", 60)]),
            "positive_ic_share_120": mean([1.0 if x > 0 else 0.0 for x in vals("mean", 120)]),
        }
    return dict(sorted(rows.items()))


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    factors = feature["factor_summaries"]

    growth_category = {k: v for k, v in factors.items() if v.get("category") == "growth"}
    valid_signal = {
        k: v for k, v in factors.items()
        if finite(v.get("latest_std")) and v.get("latest_std") > 0
        and finite(v.get("windows", {}).get("20", {}).get("coverage"))
        and v["windows"]["20"]["coverage"] >= 0.80
    }

    ranked_growth = sorted(
        (brief_factor(k, v) for k, v in growth_category.items()),
        key=lambda row: row["composite_score"],
        reverse=True,
    )
    ranked_all_growth_exposure = sorted(
        (brief_factor(k, v) for k, v in valid_signal.items() if finite(v.get("style_exposure", {}).get("growth"))),
        key=lambda row: (row["style_exposure"]["growth"], row["composite_score"]),
        reverse=True,
    )
    ranked_all_score = sorted(
        (brief_factor(k, v) for k, v in valid_signal.items()),
        key=lambda row: row["composite_score"],
        reverse=True,
    )

    suspicious = []
    for name, factor in factors.items():
        if factor.get("status") != "ok":
            suspicious.append({"factor": name, "reason": f"status={factor.get('status')}"})
        elif finite(factor.get("latest_std")) and factor.get("latest_std") == 0:
            suspicious.append({"factor": name, "reason": "latest_std=0"})
        elif finite(factor.get("windows", {}).get("20", {}).get("coverage")) and factor["windows"]["20"]["coverage"] < 0.20:
            suspicious.append({"factor": name, "reason": f"coverage_20={factor['windows']['20']['coverage']:.4f}"})

    result = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "universe": feature["universe"],
        "factor_pool": feature["factor_pool"],
        "market_state": feature["market_state"],
        "growth_style_state": feature["style_state"]["styles"]["growth"],
        "category_stats": category_stats(factors),
        "top_growth_category_by_score": ranked_growth[:25],
        "top_all_by_growth_exposure": ranked_all_growth_exposure[:25],
        "top_all_by_composite_score": ranked_all_score[:25],
        "selected_factor_details": {
            name: brief_factor(name, factors[name])
            for name in [
                "NPG_3Y",
                "OPG_3Y",
                "GROSSPROFITMARGIN_GROWTH",
                "OPERATE_MARGIN_TTM",
                "EPS_ACCELERATION",
                "AOG",
                "CON_FORECAST_NP_3MCHG",
                "ROE_TTM",
                "ABCM_V3_LONG",
            ]
            if name in factors
        },
        "suspicious_or_low_coverage": suspicious[:50],
        "resource_counts": dict(Counter(r.get("source_type") for r in manifest["resources"])),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
