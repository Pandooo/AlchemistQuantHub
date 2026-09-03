#!/usr/bin/env python3
"""As-of-only growth researcher screening for the 2025-10-31 committee prompt."""

from __future__ import annotations

import json
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-10-31.json"
OUT = Path(__file__).with_name("growth_research_summary.json")


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def fnum(value, default=0.0):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def score_row(row):
    """Screening score only; final choice remains a value judgment."""
    growth_exp = max(fnum(row["growth_exp"]), 0.0)
    ic20 = fnum(row["ic20"])
    ic60 = fnum(row["ic60"])
    ic120 = fnum(row["ic120"])
    coverage = min(fnum(row["coverage20"]), fnum(row["coverage60"]), fnum(row["coverage120"]))
    dd20 = fnum(row["top_rel_dd20"])
    stale_penalty = 0.03 if row["last_observed_date"] < "2025-10-30" else 0.0
    sparse_penalty = max(0.0, 0.9 - coverage) * 0.15
    sharp_dd_penalty = max(0.0, -0.15 - dd20) * 0.20
    return (
        0.35 * growth_exp
        + 0.75 * ic60
        + 0.55 * ic120
        + 0.20 * ic20
        + 0.05 * coverage
        - stale_penalty
        - sparse_penalty
        - sharp_dd_penalty
    )


def main():
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    lifecycle = {}
    for res in manifest["resources"]:
        if res.get("source_type") == "factor_standard":
            lifecycle[res["name"]] = {
                "category": res.get("category"),
                "lifecycle_state": res.get("lifecycle_state"),
                "validation_status": res.get("validation_status"),
                "source_path": res.get("source_path"),
            }

    rows = []
    for code, item in feature["factor_summaries"].items():
        life = lifecycle.get(code, {})
        ic = get(item, ["analysis", "ic_series", "windows"], {})
        dd = get(item, ["analysis", "drawdown", "windows"], {})
        windows = item.get("windows", {})
        row = {
            "factor": code,
            "display_name": item.get("display_name"),
            "category": item.get("category"),
            "lifecycle_state": life.get("lifecycle_state"),
            "status": item.get("status"),
            "last_observed_date": item.get("last_observed_date"),
            "latest_non_null": item.get("latest_non_null"),
            "n_symbols": item.get("n_symbols"),
            "growth_exp": get(item, ["style_exposure", "growth"]),
            "size_exp": get(item, ["style_exposure", "size"]),
            "value_btop_exp": get(item, ["style_exposure", "value_btop"]),
            "earnings_yield_exp": get(item, ["style_exposure", "earnings_yield"]),
            "beta_exp": get(item, ["style_exposure", "beta"]),
            "ic20": get(ic, ["20", "mean"]),
            "ic60": get(ic, ["60", "mean"]),
            "ic120": get(ic, ["120", "mean"]),
            "ir20": get(ic, ["20", "ir"]),
            "ir60": get(ic, ["60", "ir"]),
            "ir120": get(ic, ["120", "ir"]),
            "top_rel_dd20": get(dd, ["20", "group_top_relative_drawdown"]),
            "top_rel_dd60": get(dd, ["60", "group_top_relative_drawdown"]),
            "top_rel_dd120": get(dd, ["120", "group_top_relative_drawdown"]),
            "ls_dd20": get(dd, ["20", "long_short_drawdown"]),
            "coverage20": get(windows, ["20", "coverage"]),
            "coverage60": get(windows, ["60", "coverage"]),
            "coverage120": get(windows, ["120", "coverage"]),
            "score_path": item.get("score_path"),
            "source_path": item.get("source_path"),
        }
        row["screening_score"] = score_row(row)
        rows.append(row)

    eligible = [
        r for r in rows
        if r["status"] == "ok"
        and r["lifecycle_state"] != "withdrawn"
        and (r["latest_non_null"] or 0) >= 700
        and r["last_observed_date"] <= feature["asof_date"]
    ]
    growth = [r for r in eligible if r["category"] == "growth"]
    high_growth_exposure = sorted(
        [r for r in eligible if fnum(r["growth_exp"]) >= 0.08],
        key=lambda r: (fnum(r["growth_exp"]), fnum(r["ic60"]), fnum(r["ic120"])),
        reverse=True,
    )[:20]
    durable_growth = sorted(
        [
            r for r in growth
            if fnum(r["ic60"]) > 0
            and fnum(r["ic120"]) > 0
            and fnum(r["top_rel_dd20"]) > -0.20
        ],
        key=lambda r: r["screening_score"],
        reverse=True,
    )[:20]
    recent_stress = sorted(
        [
            r for r in growth
            if fnum(r["ic20"]) < -0.10
            or fnum(r["top_rel_dd20"]) < -0.25
        ],
        key=lambda r: (fnum(r["ic20"]), fnum(r["top_rel_dd20"])),
    )[:20]
    all_screened = sorted(eligible, key=lambda r: r["screening_score"], reverse=True)[:35]

    growth_ic20 = [fnum(r["ic20"]) for r in growth if r["ic20"] is not None]
    growth_ic60 = [fnum(r["ic60"]) for r in growth if r["ic60"] is not None]
    growth_ic120 = [fnum(r["ic120"]) for r in growth if r["ic120"] is not None]
    growth_exp_values = [fnum(r["growth_exp"]) for r in growth if r["growth_exp"] is not None]

    out = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "market_state": feature["market_state"],
        "style_state_growth": feature["style_state"]["styles"]["growth"],
        "factor_pool": feature["factor_pool"],
        "growth_factor_population": {
            "count": len(growth),
            "ic20_median": median(growth_ic20),
            "ic60_median": median(growth_ic60),
            "ic120_median": median(growth_ic120),
            "growth_exposure_median": median(growth_exp_values),
            "positive_ic20_count": sum(1 for x in growth_ic20 if x > 0),
            "positive_ic60_count": sum(1 for x in growth_ic60 if x > 0),
            "positive_ic120_count": sum(1 for x in growth_ic120 if x > 0),
        },
        "top_all_screened": all_screened,
        "durable_growth_candidates": durable_growth,
        "high_growth_exposure_candidates": high_growth_exposure,
        "recent_stress_growth_factors": recent_stress,
        "candidate_detail": {
            code: next((r for r in rows if r["factor"] == code), None)
            for code in [
                "RECON_QUART_NP_YOY",
                "RECON_DELTA_ROE",
                "NP_Q_STDADJ_PBADJ_ACCELERATION",
                "NP_Q_STDADJ_ACCELERATION",
                "SUE_2ND",
                "SUE",
                "SUR",
                "FORECAST_NP_YOY_FY2",
                "NP_TTM_YOY",
                "ROE_PROTECTOR",
                "OP_TTM_YOY",
            ]
        },
        "data_gaps": [
            "feature_pack 提供 CNE5 growth 暴露水平和横截面分布, 但不提供 growth 风格收益序列；本脚本未直接估计成长风格过去一年/半年/季度收益。",
            "feature_pack 提供中证800整体估值、利率、换手和行业状态, 未提供成长高暴露组合相对估值或盈利预测扩散度。",
            "本阶段未计算候选因子间相关性、行业中性后 IC、组合换手和持仓集中度；这些应由 post_selection_diagnostics 或 manager 技术判断处理。",
        ],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
