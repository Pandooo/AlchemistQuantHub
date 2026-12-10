#!/usr/bin/env python3
import json
import math
from pathlib import Path


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "quant_core").exists())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-06-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-06-30.json"
OUT = Path(__file__).with_name("value_research_summary.json")


def num(x, default=0.0):
    return x if isinstance(x, (int, float)) and math.isfinite(x) else default


def get_window(summary, section, window, field):
    return (((summary.get("analysis") or {}).get(section) or {}).get("windows") or {}).get(window, {}).get(field)


def summarize_factor(code, item):
    exposures = item.get("style_exposure") or {}
    latest_non_null = item.get("latest_non_null") or 0
    n_symbols = item.get("n_symbols") or 800
    coverage_now = latest_non_null / n_symbols if n_symbols else 0.0
    row = {
        "factor": code,
        "category": item.get("category"),
        "display_name": item.get("display_name"),
        "latest_non_null": latest_non_null,
        "coverage_now": coverage_now,
        "ic20": get_window(item, "ic_series", "20", "mean"),
        "ic60": get_window(item, "ic_series", "60", "mean"),
        "ic120": get_window(item, "ic_series", "120", "mean"),
        "ir20": get_window(item, "ic_series", "20", "ir"),
        "drawdown20": get_window(item, "drawdown", "20", "group_top_relative_drawdown"),
        "drawdown60": get_window(item, "drawdown", "60", "group_top_relative_drawdown"),
        "drawdown120": get_window(item, "drawdown", "120", "group_top_relative_drawdown"),
        "value_btop": exposures.get("value_btop"),
        "earnings_yield": exposures.get("earnings_yield"),
        "growth": exposures.get("growth"),
        "size": exposures.get("size"),
        "score_path": item.get("score_path"),
        "source_path": item.get("source_path"),
    }
    row["value_purity"] = num(row["value_btop"]) + num(row["earnings_yield"]) - 0.35 * abs(num(row["growth"]))
    row["recent_strength"] = 0.45 * num(row["ic20"]) + 0.35 * num(row["ic60"]) + 0.20 * num(row["ic120"])
    row["drawdown_penalty"] = abs(min(num(row["drawdown20"]), num(row["drawdown60"]), num(row["drawdown120"])))
    row["coverage_penalty"] = max(0.0, 0.95 - coverage_now)
    row["research_score"] = (
        1.6 * row["recent_strength"]
        + 0.35 * row["value_purity"]
        - 0.35 * row["drawdown_penalty"]
        - 0.8 * row["coverage_penalty"]
    )
    return row


def main():
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    factors = [summarize_factor(code, item) for code, item in fp["factor_summaries"].items()]
    value_factors = [r for r in factors if r["category"] == "value"]
    quality_value = [
        r for r in factors
        if r["category"] in {"value", "profit"}
        and r["latest_non_null"] >= 500
        and (num(r["value_btop"]) + num(r["earnings_yield"])) > 0.55
        and num(r["ic60"]) > 0.04
    ]
    selected_codes = ["BP_MRQ", "RECON_PB_ROE", "RECON_QUART_EP", "RECON_EPTTM_ZSCORE", "EXPECTED_DIVIDEND_YIELD"]
    selected = [next(r for r in factors if r["factor"] == code) for code in selected_codes]
    rejected_codes = ["DIVIDEND_RATE", "DIV_RATIO", "DIV_RATIO2", "PB_MRQ", "QUALITY_VALUE_BLEND", "VALUE_BLEND", "OVERNIGHT_CORR_COMBINED"]
    rejected = [next(r for r in factors if r["factor"] == code) for code in rejected_codes]
    out = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "market_state": {
            "fed_model": fp["market_state"]["fed_model"],
            "index_indicators": fp["market_state"]["index_indicators"],
            "returns": fp["market_state"]["returns"],
            "turnover": fp["market_state"]["turnover"],
        },
        "style_state_value": fp["style_state"]["styles"]["value"],
        "top_value_by_research_score": sorted(value_factors, key=lambda r: r["research_score"], reverse=True)[:12],
        "top_quality_value_candidates": sorted(quality_value, key=lambda r: r["research_score"], reverse=True)[:12],
        "selected_factors": selected,
        "rejected_factors": rejected,
        "resource_counts": {
            "total": len(manifest["resources"]),
            "matrix": sum(1 for r in manifest["resources"] if r.get("source_type") == "matrix"),
            "factor_cache": sum(1 for r in manifest["resources"] if r.get("source_type") == "factor_cache"),
            "factor_standard": sum(1 for r in manifest["resources"] if r.get("source_type") == "factor_standard"),
        },
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
