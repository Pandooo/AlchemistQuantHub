#!/usr/bin/env python3
"""Small-cap value-judgment helper for the 2024-06-28 committee prompt."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-06-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-06-28.json"
OUT = Path(__file__).with_name("small_cap_analysis.json")


def metric(summary: dict, window: str, field: str, default=None):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(window, {})
        .get(field, default)
    )


def drawdown(summary: dict, window: str, field: str, default=None):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(window, {})
        .get(field, default)
    )


def rounded(value, ndigits=6):
    if value is None:
        return None
    return round(float(value), ndigits)


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())
    summaries = fp["factor_summaries"]

    rows = []
    for code, summary in summaries.items():
        exposure = summary.get("style_exposure", {})
        size_exp = exposure.get("size")
        if size_exp is None:
            continue
        ic20 = metric(summary, "20", "mean")
        ic60 = metric(summary, "60", "mean")
        ic120 = metric(summary, "120", "mean")
        ir20 = metric(summary, "20", "ir")
        ir60 = metric(summary, "60", "ir")
        dd20 = drawdown(summary, "20", "group_top_relative_drawdown")
        dd60 = drawdown(summary, "60", "group_top_relative_drawdown")
        coverage20 = summary.get("windows", {}).get("20", {}).get("coverage")
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "status": summary.get("status"),
                "last_observed_date": summary.get("last_observed_date"),
                "size_exposure": size_exp,
                "beta_exposure": exposure.get("beta"),
                "growth_exposure": exposure.get("growth"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "value_btop_exposure": exposure.get("value_btop"),
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
                "dd20_top_relative": dd20,
                "dd60_top_relative": dd60,
                "coverage20": coverage20,
                "small_cap_score": (
                    (-size_exp) * 0.35
                    + (ic20 or 0.0) * 0.30
                    + (ic60 or 0.0) * 0.20
                    + (ic120 or 0.0) * 0.10
                    + min((coverage20 or 0.0), 1.0) * 0.05
                ),
            }
        )

    registered = [
        r
        for r in rows
        if r["status"] == "ok"
        and r["last_observed_date"] <= fp["asof_date"]
        and r["coverage20"] is not None
        and r["coverage20"] >= 0.95
    ]
    small = [r for r in registered if r["size_exposure"] <= -0.15]
    small_positive = [
        r
        for r in small
        if (r["ic20_mean"] or 0.0) > 0
        and (r["ic60_mean"] or 0.0) > 0
        and (r["ic120_mean"] or 0.0) > 0
    ]
    small_recent_bad = [
        r
        for r in small
        if (r["ic20_mean"] or 0.0) < -0.05
        or (r["dd20_top_relative"] is not None and r["dd20_top_relative"] < -0.10)
    ]
    top_by_score = sorted(small, key=lambda x: x["small_cap_score"], reverse=True)[:20]
    top_by_neg_size = sorted(registered, key=lambda x: x["size_exposure"])[:20]
    top_by_ic20 = sorted(small, key=lambda x: x["ic20_mean"] or -999, reverse=True)[:20]
    top_by_ic60 = sorted(small, key=lambda x: x["ic60_mean"] or -999, reverse=True)[:20]
    explicit_size = [r for r in registered if r["category"] == "size"]
    liquidity = [r for r in registered if r["category"] == "liquidity"]
    volatility = [r for r in registered if r["category"] in {"volatility", "other"} and ("STD" in r["factor"] or "ATR" in r["factor"])]

    out = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "resource_manifest_hash": rm.get("resource_manifest_hash"),
        "counts": {
            "all_factors": len(rows),
            "registered_with_coverage": len(registered),
            "negative_size_exposure_le_-0.15": len(small),
            "small_cap_positive_ic_20_60_120": len(small_positive),
            "small_cap_recent_bad": len(small_recent_bad),
        },
        "market_state": fp["market_state"],
        "style_state_small_cap": fp["style_state"]["styles"]["small_cap"],
        "top_by_score": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in top_by_score],
        "top_by_negative_size_exposure": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in top_by_neg_size],
        "top_small_cap_by_ic20": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in top_by_ic20],
        "top_small_cap_by_ic60": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in top_by_ic60],
        "explicit_size_factors": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in explicit_size],
        "liquidity_factors": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in liquidity],
        "volatility_proxy_factors": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in volatility],
        "small_cap_recent_bad": [{k: rounded(v) if isinstance(v, float) else v for k, v in r.items()} for r in small_recent_bad[:40]],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
