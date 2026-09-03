#!/usr/bin/env python3
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
ROUND_DIR = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4"
FEATURE_PACK = ROUND_DIR / "feature_packs/2025-09-30.json"
RESOURCE_MANIFEST = ROUND_DIR / "resource_manifests/2025-09-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get(dct, path, default=None):
    cur = dct
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def num(x, default=0.0):
    return x if isinstance(x, (int, float)) else default


def main():
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    rows = []
    for code, s in fp["factor_summaries"].items():
        ic20 = get(s, ["analysis", "ic_series", "windows", "20", "mean"])
        ic60 = get(s, ["analysis", "ic_series", "windows", "60", "mean"])
        ic120 = get(s, ["analysis", "ic_series", "windows", "120", "mean"])
        latest_ic = get(s, ["analysis", "ic_series", "latest"])
        top_dd = get(s, ["analysis", "drawdown", "windows", "20", "group_top_relative_drawdown"])
        ls_dd = get(s, ["analysis", "drawdown", "windows", "20", "long_short_drawdown"])
        coverage = get(s, ["windows", "20", "coverage"], 0.0)
        value_btop = get(s, ["style_exposure", "value_btop"])
        earnings_yield = get(s, ["style_exposure", "earnings_yield"])
        size = get(s, ["style_exposure", "size"])
        growth = get(s, ["style_exposure", "growth"])
        stability = sum(1 for v in [ic20, ic60, ic120] if isinstance(v, (int, float)) and v > 0)
        value_alignment = max(0.0, num(value_btop)) + max(0.0, num(earnings_yield))
        recent_score = (
            0.45 * num(ic20)
            + 0.25 * num(ic60)
            + 0.15 * num(ic120)
            + 0.10 * num(latest_ic)
            + 0.05 * min(max(num(coverage), 0.0), 1.0)
        )
        risk_penalty = 0.10 * abs(min(num(top_dd), 0.0)) + 0.05 * abs(min(num(ls_dd), 0.0))
        value_score = recent_score + 0.12 * value_alignment + 0.03 * stability - risk_penalty
        rows.append(
            {
                "factor": code,
                "category": s.get("category"),
                "display_name": s.get("display_name"),
                "last_observed_date": s.get("last_observed_date"),
                "coverage_20": coverage,
                "ic20": ic20,
                "ic60": ic60,
                "ic120": ic120,
                "latest_ic": latest_ic,
                "top_rel_drawdown": top_dd,
                "long_short_drawdown": ls_dd,
                "latest_non_null": s.get("latest_non_null"),
                "value_btop": value_btop,
                "earnings_yield": earnings_yield,
                "size": size,
                "growth": growth,
                "stability_positive_windows": stability,
                "value_alignment": value_alignment,
                "value_research_score": value_score,
            }
        )

    value_rows = [r for r in rows if r["category"] == "value"]
    value_sorted = sorted(value_rows, key=lambda r: r["value_research_score"], reverse=True)
    stable_sorted = sorted(
        [
            r
            for r in value_rows
            if r["coverage_20"] and r["coverage_20"] > 0.8 and r["stability_positive_windows"] >= 2
        ],
        key=lambda r: (r["stability_positive_windows"], r["ic120"] or -999, r["ic60"] or -999),
        reverse=True,
    )
    recent_sorted = sorted(
        [r for r in value_rows if r["coverage_20"] and r["coverage_20"] > 0.8],
        key=lambda r: (r["ic20"] or -999, r["latest_ic"] or -999),
        reverse=True,
    )

    fieldnames = list(rows[0].keys())
    for name, data in [
        ("value_factor_rank.csv", value_sorted),
        ("stable_value_factor_rank.csv", stable_sorted),
        ("recent_value_factor_rank.csv", recent_sorted),
    ]:
        with (OUT_DIR / name).open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(data)

    resources_by_type = {}
    for r in manifest["resources"]:
        resources_by_type[r["source_type"]] = resources_by_type.get(r["source_type"], 0) + 1

    dossier = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "resource_count_by_type": resources_by_type,
        "market_state": fp["market_state"],
        "value_style_state": fp["style_state"]["styles"]["value"],
        "top_recent_value": recent_sorted[:8],
        "top_stable_value": stable_sorted[:8],
        "top_composite_value_score": value_sorted[:10],
        "candidate_snapshot": {
            code: fp["factor_summaries"].get(code)
            for code in [
                "SP_LOG_OLS_RESID",
                "RECON_PB_ROE",
                "EP_TTM_PCT_1Y",
                "RECON_EPTTM_ZSCORE",
                "BP_MRQ",
                "DIVIDEND_RATE",
                "VALUE_BLEND",
                "QUALITY_VALUE_BLEND",
                "OVERNIGHT_CORR_COMBINED",
            ]
        },
    }
    (OUT_DIR / "value_research_dossier.json").write_text(
        json.dumps(dossier, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
