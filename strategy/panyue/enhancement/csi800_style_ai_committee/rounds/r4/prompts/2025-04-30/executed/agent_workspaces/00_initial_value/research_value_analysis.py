#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-04-30.json"
OUT = Path(__file__).with_name("value_research_summary.json")


def _get(d: dict, path: list[str], default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _num(value, default=0.0):
    return default if value is None else float(value)


def factor_row(code: str, summary: dict, lifecycle: dict | None = None) -> dict:
    ic = _get(summary, ["analysis", "ic_series", "windows"], {})
    dd = _get(summary, ["analysis", "drawdown", "windows"], {})
    style = summary.get("style_exposure") or {}
    coverage_20 = _get(summary, ["windows", "20", "coverage"], 0.0)
    latest_non_null = summary.get("latest_non_null") or 0
    ic20 = _get(ic, ["20", "mean"])
    ic60 = _get(ic, ["60", "mean"])
    ic120 = _get(ic, ["120", "mean"])
    ir20 = _get(ic, ["20", "ir"])
    ir60 = _get(ic, ["60", "ir"])
    drawdown20 = _get(dd, ["20", "group_top_relative_drawdown"])
    drawdown60 = _get(dd, ["60", "group_top_relative_drawdown"])
    drawdown120 = _get(dd, ["120", "group_top_relative_drawdown"])
    value_btop = style.get("value_btop")
    earny = style.get("earnings_yield")
    beta = style.get("beta")
    growth = style.get("growth")
    score = (
        2.4 * _num(ic60)
        + 1.4 * _num(ic120)
        + 0.8 * _num(ic20)
        + 0.35 * _num(value_btop)
        + 0.25 * _num(earny)
        - 0.12 * abs(_num(growth))
        - 0.08 * max(_num(beta), 0.0)
        + 0.5 * _num(coverage_20)
        + 0.8 * _num(drawdown20)
        + 0.35 * _num(drawdown60)
    )
    return {
        "factor_code": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "status": summary.get("status"),
        "lifecycle_state": (lifecycle or {}).get("lifecycle_state"),
        "validation_status": (lifecycle or {}).get("validation_status"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": latest_non_null,
        "coverage_20": coverage_20,
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "drawdown20_top_relative": drawdown20,
        "drawdown60_top_relative": drawdown60,
        "drawdown120_top_relative": drawdown120,
        "value_btop_exposure": value_btop,
        "earnings_yield_exposure": earny,
        "beta_exposure": beta,
        "growth_exposure": growth,
        "score": score,
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    summaries = feature_pack["factor_summaries"]

    lifecycle_by_code = {
        res["name"]: {
            "lifecycle_state": res.get("lifecycle_state"),
            "validation_status": res.get("validation_status"),
        }
        for res in manifest["resources"]
        if res.get("source_type") == "factor_standard"
    }
    all_rows = [factor_row(code, summary, lifecycle_by_code.get(code)) for code, summary in summaries.items()]
    usable = [
        row
        for row in all_rows
        if row["status"] == "ok"
        and row["lifecycle_state"] == "registered"
        and row["latest_non_null"] >= 700
        and row["coverage_20"] >= 0.95
        and row["last_observed_date"] <= feature_pack["asof_date"]
    ]

    value_or_quality = [
        row
        for row in usable
        if row["category"] in {"value", "profit"}
        or _num(row["value_btop_exposure"]) >= 0.25
        or _num(row["earnings_yield_exposure"]) >= 0.35
    ]
    value_rank = sorted(value_or_quality, key=lambda row: row["score"], reverse=True)
    by_category = {}
    for row in usable:
        by_category.setdefault(row["category"], 0)
        by_category[row["category"]] += 1

    rejected_watch = {}
    for code in ["VALUE_BLEND", "BP_LOG_OLS_RESID", "BP_MRQ_PCT_1Y", "DIV_RATIO", "DIV_RATIO2", "PE_TTM", "EP_TTM"]:
        if code in summaries:
            rejected_watch[code] = factor_row(code, summaries[code], lifecycle_by_code.get(code))

    matrix_resources = [res for res in manifest["resources"] if res.get("source_type") == "matrix"]
    factor_resources = [res for res in manifest["resources"] if res.get("source_type") == "factor_cache"]
    value_style = feature_pack["style_state"]["styles"]["value"]["inputs"]

    out = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "style_value_state": value_style,
        "usable_factor_count": len(usable),
        "usable_by_category": by_category,
        "top_value_or_quality_rank": value_rank[:30],
        "value_category_rank": [row for row in value_rank if row["category"] == "value"][:30],
        "profit_category_rank": [row for row in value_rank if row["category"] == "profit"][:20],
        "rejected_watch": rejected_watch,
        "matrix_resources": [
            {
                "name": res["name"],
                "role": res.get("role"),
                "metadata_md": res.get("metadata_md"),
                "max_observed_date": res.get("max_observed_date"),
            }
            for res in matrix_resources
        ],
        "factor_cache_count": len(factor_resources),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
