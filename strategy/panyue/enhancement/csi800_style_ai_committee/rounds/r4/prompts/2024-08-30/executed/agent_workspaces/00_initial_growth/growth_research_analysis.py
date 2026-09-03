from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-08-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-08-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get(obj: dict, path: list[str], default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def safe_float(value):
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def main() -> None:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    rows = []
    for code, item in pack["factor_summaries"].items():
        ic120 = safe_float(get(item, ["analysis", "ic_series", "windows", "120", "mean"]))
        ic60 = safe_float(get(item, ["analysis", "ic_series", "windows", "60", "mean"]))
        ic20 = safe_float(get(item, ["analysis", "ic_series", "windows", "20", "mean"]))
        ir120 = safe_float(get(item, ["analysis", "ic_series", "windows", "120", "ir"]))
        latest_ic = safe_float(get(item, ["analysis", "ic_series", "latest"]))
        dd60 = safe_float(get(item, ["analysis", "drawdown", "windows", "60", "group_top_relative_drawdown"]))
        dd120 = safe_float(get(item, ["analysis", "drawdown", "windows", "120", "group_top_relative_drawdown"]))
        latest_non_null = safe_float(item.get("latest_non_null"))
        growth_exp = safe_float(get(item, ["style_exposure", "growth"], 0.0)) or 0.0
        size_exp = safe_float(get(item, ["style_exposure", "size"], 0.0)) or 0.0
        ey_exp = safe_float(get(item, ["style_exposure", "earnings_yield"], 0.0)) or 0.0
        btop_exp = safe_float(get(item, ["style_exposure", "value_btop"], 0.0)) or 0.0
        coverage = latest_non_null / pack["universe"]["n_symbols"] if latest_non_null is not None else 0.0

        recent_penalty = 0.0
        if ic20 is not None and ic20 < 0:
            recent_penalty += abs(ic20)
        if latest_ic is not None and latest_ic < 0:
            recent_penalty += min(abs(latest_ic), 0.15)
        drawdown_penalty = min(abs(dd60 or 0.0), 0.20)

        signal_score = (
            (ic120 or 0.0) * 0.45
            + (ic60 or 0.0) * 0.25
            + (ic20 or 0.0) * 0.15
            + min(max(growth_exp, 0.0), 0.30) * 0.10
            + max(coverage - 0.95, -0.2) * 0.05
            - recent_penalty * 0.25
            - drawdown_penalty * 0.10
        )
        rows.append(
            {
                "factor": code,
                "category": item.get("category"),
                "display_name": item.get("display_name"),
                "coverage": coverage,
                "growth_exposure": growth_exp,
                "size_exposure": size_exp,
                "earnings_yield_exposure": ey_exp,
                "value_btop_exposure": btop_exp,
                "ic120_mean": ic120,
                "ic60_mean": ic60,
                "ic20_mean": ic20,
                "ir120": ir120,
                "latest_ic": latest_ic,
                "dd60_top_relative": dd60,
                "dd120_top_relative": dd120,
                "score": signal_score,
                "score_path": item.get("score_path"),
                "source_path": item.get("source_path"),
            }
        )

    growth_like = [
        r
        for r in rows
        if r["category"] in {"growth", "profit", "sentiment"}
        and r["coverage"] >= 0.90
        and (r["ic120_mean"] or -1.0) > 0
    ]
    top_growth_like = sorted(growth_like, key=lambda r: r["score"], reverse=True)[:30]
    pure_growth = [r for r in rows if r["category"] == "growth"]
    positive_growth_exposure = sorted(
        [r for r in rows if r["coverage"] >= 0.90 and r["growth_exposure"] > 0.05],
        key=lambda r: (r["growth_exposure"], r["ic120_mean"] or -1.0),
        reverse=True,
    )[:30]
    negative_recent_growth = sorted(
        [
            r
            for r in pure_growth
            if (r["ic120_mean"] or 0.0) > 0 and ((r["ic20_mean"] or 0.0) < 0 or (r["latest_ic"] or 0.0) < 0)
        ],
        key=lambda r: r["ic120_mean"] or 0.0,
        reverse=True,
    )

    candidate_codes = [
        "RECON_QUART_NP_YOY",
        "RECON_DELTA_ROE",
        "NP_TTM_YOY_STB_2Y",
        "ROE_RANK_STB_3Y",
        "SUE",
        "AOG",
        "FORECAST_NP_YOY_FY1",
        "OP_TTM_YOY",
    ]
    candidates = {r["factor"]: dict(r) for r in rows if r["factor"] in candidate_codes}

    resource_lookup = {
        r.get("name"): r
        for r in manifest["resources"]
        if r.get("source_type") in {"factor_standard", "factor_cache"}
    }
    for code, row in candidates.items():
        row["resource"] = resource_lookup.get(code)

    output = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "market_state": pack["market_state"],
        "style_state_growth": pack["style_state"]["styles"]["growth"],
        "factor_pool": pack["factor_pool"],
        "category_counts": {
            category: sum(1 for r in rows if r["category"] == category)
            for category in sorted({r["category"] for r in rows})
        },
        "top_growth_like": top_growth_like,
        "positive_growth_exposure": positive_growth_exposure,
        "negative_recent_growth": negative_recent_growth[:20],
        "candidate_details": candidates,
    }

    (OUT_DIR / "growth_research_summary.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (OUT_DIR / "growth_factor_rank.csv").open("w", encoding="utf-8", newline="") as f:
        fieldnames = list(rows[0].keys())
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in sorted(rows, key=lambda r: r["score"], reverse=True):
            writer.writerow(row)


if __name__ == "__main__":
    main()
