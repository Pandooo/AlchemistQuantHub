#!/usr/bin/env python3
"""PIT value researcher analysis for the 2024-04-30 CSI800 committee pack."""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "strategy").exists() and (parent / "factor").exists()
)
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-04-30.json"
OUT_DIR = Path(__file__).resolve().parent


def get_window(summary: dict, window: str) -> dict:
    return summary.get("analysis", {}).get("ic_series", {}).get("windows", {}).get(window, {}) or {}


def get_drawdown(summary: dict, window: str) -> dict:
    return summary.get("analysis", {}).get("drawdown", {}).get("windows", {}).get(window, {}) or {}


def as_float(value, default=0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def main() -> None:
    pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    standards = {
        row["name"]: row
        for row in manifest["resources"]
        if row.get("source_type") == "factor_standard"
    }

    rows = []
    for code, summary in pack["factor_summaries"].items():
        exposure = summary.get("style_exposure", {}) or {}
        ic = summary.get("analysis", {}).get("ic_series", {}) or {}
        dd20 = get_drawdown(summary, "20")
        dd60 = get_drawdown(summary, "60")
        dd120 = get_drawdown(summary, "120")
        w20 = get_window(summary, "20")
        w60 = get_window(summary, "60")
        w120 = get_window(summary, "120")
        category = summary.get("category")
        lifecycle = standards.get(code, {}).get("lifecycle_state")
        registered = lifecycle == "registered"
        coverage20 = as_float((summary.get("windows", {}).get("20") or {}).get("coverage"))
        value_btop = as_float(exposure.get("value_btop"))
        earnings_yield = as_float(exposure.get("earnings_yield"))
        growth = as_float(exposure.get("growth"))
        size = as_float(exposure.get("size"))
        beta = as_float(exposure.get("beta"))
        ic20 = as_float(w20.get("mean"))
        ic60 = as_float(w60.get("mean"))
        ic120 = as_float(w120.get("mean"))
        ir20 = as_float(w20.get("ir"))
        ir60 = as_float(w60.get("ir"))
        ir120 = as_float(w120.get("ir"))
        latest_ic = as_float(ic.get("latest"))
        top_dd20 = as_float(dd20.get("group_top_relative_drawdown"))
        top_dd60 = as_float(dd60.get("group_top_relative_drawdown"))
        top_dd120 = as_float(dd120.get("group_top_relative_drawdown"))
        ls_dd20 = as_float(dd20.get("long_short_drawdown"))
        ls_dd60 = as_float(dd60.get("long_short_drawdown"))
        ls_dd120 = as_float(dd120.get("long_short_drawdown"))

        value_exposure = 0.55 * value_btop + 0.45 * earnings_yield
        value_quality = value_exposure + 0.25 * max(-growth, 0.0) + 0.15 * max(-beta, 0.0)
        ic_score = 0.35 * ic20 + 0.35 * ic60 + 0.30 * ic120
        stability = min(ic20, ic60, ic120)
        drawdown_penalty = abs(min(top_dd20, top_dd60, top_dd120, ls_dd20, ls_dd60, ls_dd120, 0.0))
        freshness_penalty = 0.0 if summary.get("last_observed_date") == pack["asof_date"] else 0.05
        status_penalty = 0.0 if registered and summary.get("status") == "ok" else 0.20
        composite = (
            0.45 * ic_score
            + 0.30 * value_quality
            + 0.15 * max(latest_ic, -0.2)
            + 0.10 * coverage20
            - 0.35 * drawdown_penalty
            - freshness_penalty
            - status_penalty
        )
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": category,
                "source_path": summary.get("source_path"),
                "score_path": summary.get("score_path"),
                "last_observed_date": summary.get("last_observed_date"),
                "status": summary.get("status"),
                "lifecycle_state": lifecycle,
                "coverage20": coverage20,
                "value_btop": value_btop,
                "earnings_yield": earnings_yield,
                "growth": growth,
                "size": size,
                "beta": beta,
                "value_exposure": value_exposure,
                "value_quality": value_quality,
                "ic_latest": latest_ic,
                "ic20_mean": ic20,
                "ic60_mean": ic60,
                "ic120_mean": ic120,
                "ir20": ir20,
                "ir60": ir60,
                "ir120": ir120,
                "ic_stability_min": stability,
                "top_dd20": top_dd20,
                "top_dd60": top_dd60,
                "top_dd120": top_dd120,
                "ls_dd20": ls_dd20,
                "ls_dd60": ls_dd60,
                "ls_dd120": ls_dd120,
                "composite_value_research_score": composite,
            }
        )

    fieldnames = list(rows[0].keys())
    all_csv = OUT_DIR / "value_factor_screen.csv"
    with all_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: r["composite_value_research_score"], reverse=True))

    value_rows = [r for r in rows if r["category"] == "value"]
    eligible = [
        r
        for r in rows
        if r["lifecycle_state"] == "registered"
        and r["status"] == "ok"
        and r["last_observed_date"] == pack["asof_date"]
        and r["coverage20"] >= 0.95
    ]
    screens = {
        "top_value_category_by_composite": sorted(
            value_rows, key=lambda r: r["composite_value_research_score"], reverse=True
        )[:20],
        "top_all_by_value_exposure": sorted(
            eligible, key=lambda r: r["value_exposure"], reverse=True
        )[:20],
        "top_all_by_value_research_score": sorted(
            eligible, key=lambda r: r["composite_value_research_score"], reverse=True
        )[:25],
        "strong_value_exposure_negative_recent_ic": [
            r
            for r in sorted(eligible, key=lambda r: r["value_exposure"], reverse=True)
            if r["value_exposure"] > 0.15 and (r["ic20_mean"] < 0 or r["ic_latest"] < 0)
        ][:25],
        "value_category_negative_or_stale": [
            r
            for r in sorted(value_rows, key=lambda r: r["value_exposure"], reverse=True)
            if r["lifecycle_state"] != "registered"
            or r["last_observed_date"] != pack["asof_date"]
            or r["ic20_mean"] < 0
            or r["ic60_mean"] < 0
        ][:30],
    }
    (OUT_DIR / "value_screen_summary.json").write_text(
        json.dumps(screens, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    market = pack["market_state"]
    style = pack["style_state"]["styles"]["value"]["inputs"]
    concise = {
        "asof_date": pack["asof_date"],
        "rebalance_date": pack["rebalance_date"],
        "factor_pool": pack["factor_pool"],
        "market_value_state": {
            "fed_spread": market["fed_model"]["fed_spread"],
            "equity_earnings_yield": market["fed_model"]["equity_earnings_yield"],
            "rf_latest_decimal": market["fed_model"]["rf_latest_decimal"],
            "rf_percentile_5y": market["fed_model"]["rf_percentile_5y"],
            "pe_ttm": market["index_indicators"]["pe_ttm"],
            "pb_lf": market["index_indicators"]["pb_lf"],
            "dividend_yield_ttm": market["index_indicators"]["dividend_yield_ttm"],
            "turnover": market["turnover"],
            "benchmark_returns": market["returns"]["benchmark"],
        },
        "cne5_value_state": style,
        "top_industry_returns": market["industry"].get("top_industry_returns"),
        "selected_screen_head": screens["top_all_by_value_research_score"][:10],
        "value_category_head": screens["top_value_category_by_composite"][:10],
        "counterexamples_head": screens["strong_value_exposure_negative_recent_ic"][:10],
    }
    (OUT_DIR / "value_research_dossier.json").write_text(
        json.dumps(concise, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps({
        "rows": len(rows),
        "eligible": len(eligible),
        "outputs": [
            str(all_csv.relative_to(ROOT)),
            str((OUT_DIR / "value_screen_summary.json").relative_to(ROOT)),
            str((OUT_DIR / "value_research_dossier.json").relative_to(ROOT)),
        ],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
