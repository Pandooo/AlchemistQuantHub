#!/usr/bin/env python3
"""Screen value-style evidence from a PIT feature pack.

This script only reads the generated feature pack and resource manifest for the
current rebalance date. It does not read post-rebalance returns or run portfolio
optimization/backtests.
"""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
WORKSPACE = Path(__file__).resolve().parent
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-02-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-02-28.json"
ASOF = date.fromisoformat("2025-02-27")


def _get(d: dict, path: list[str], default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _f(value, default=0.0) -> float:
    return default if value is None else float(value)


def factor_row(code: str, summary: dict) -> dict:
    ic_windows = _get(summary, ["analysis", "ic_series", "windows"], {})
    dd_windows = _get(summary, ["analysis", "drawdown", "windows"], {})
    exposure = summary.get("style_exposure") or {}
    coverage20 = _get(summary, ["windows", "20", "coverage"])
    latest_date = summary.get("last_observed_date")
    value_affinity = max(0.0, _f(exposure.get("earnings_yield"))) + 0.7 * max(0.0, _f(exposure.get("value_btop")))
    recent_skill = (
        0.9 * _f(_get(ic_windows, ["20", "mean"]))
        + 0.7 * _f(_get(ic_windows, ["60", "mean"]))
        + 0.3 * _f(_get(ic_windows, ["120", "mean"]))
        + 0.15 * _f(_get(summary, ["analysis", "ic_series", "latest"]))
    )
    risk_penalty = (
        0.15 * abs(min(0.0, _f(_get(dd_windows, ["20", "group_top_relative_drawdown"]))))
        + 0.08 * abs(min(0.0, _f(_get(dd_windows, ["60", "long_short_drawdown"]))))
    )
    stale_penalty = 0.08 if latest_date != "2025-02-27" else 0.0
    coverage_penalty = 0.15 if coverage20 is not None and coverage20 < 0.9 else 0.0
    raw_score = value_affinity + recent_skill - risk_penalty - stale_penalty - coverage_penalty
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "last_observed_date": latest_date,
        "latest_non_null": summary.get("latest_non_null"),
        "coverage20": coverage20,
        "ic20_mean": _get(ic_windows, ["20", "mean"]),
        "ic60_mean": _get(ic_windows, ["60", "mean"]),
        "ic120_mean": _get(ic_windows, ["120", "mean"]),
        "latest_ic": _get(summary, ["analysis", "ic_series", "latest"]),
        "top_relative_drawdown20": _get(dd_windows, ["20", "group_top_relative_drawdown"]),
        "top_relative_drawdown60": _get(dd_windows, ["60", "group_top_relative_drawdown"]),
        "long_short_drawdown60": _get(dd_windows, ["60", "long_short_drawdown"]),
        "earnings_yield_exposure": exposure.get("earnings_yield"),
        "value_btop_exposure": exposure.get("value_btop"),
        "beta_exposure": exposure.get("beta"),
        "growth_exposure": exposure.get("growth"),
        "size_exposure": exposure.get("size"),
        "value_affinity_score": value_affinity,
        "recent_skill_score": recent_skill,
        "risk_penalty": risk_penalty,
        "stale_penalty": stale_penalty,
        "coverage_penalty": coverage_penalty,
        "screen_score": raw_score,
    }


def matrix_metadata_row(resource: dict) -> dict:
    md_path = ROOT / resource["metadata_md"]
    text = md_path.read_text(encoding="utf-8")
    wanted_prefixes = {
        "- matrix 来源:": "matrix_source",
        "- 数据变形描述:": "transform",
        "- 适用范围:": "scope",
        "- 时间范围:": "date_range",
        "- 频率:": "frequency",
        "- 已知局限:": "known_limits",
    }
    parsed = {
        "name": resource.get("name"),
        "role": resource.get("role"),
        "max_observed_date": resource.get("max_observed_date"),
        "metadata_md": resource.get("metadata_md"),
    }
    for line in text.splitlines():
        for prefix, key in wanted_prefixes.items():
            if line.startswith(prefix):
                parsed[key] = line[len(prefix) :].strip()
    return parsed


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    resource_date_violations = []
    for resource in manifest["resources"]:
        observed = resource.get("max_observed_date")
        if observed and date.fromisoformat(observed) > ASOF:
            resource_date_violations.append(
                {
                    "name": resource.get("name"),
                    "source_type": resource.get("source_type"),
                    "max_observed_date": observed,
                }
            )

    rows = [factor_row(code, summary) for code, summary in feature_pack["factor_summaries"].items()]
    rows.sort(key=lambda item: item["screen_score"], reverse=True)
    value_rows = [row for row in rows if row["category"] == "value"]
    value_affine_rows = [
        row
        for row in rows
        if _f(row["earnings_yield_exposure"]) > 0.4
        and _f(row["value_btop_exposure"]) > 0.25
        and row["coverage20"] is not None
        and row["coverage20"] >= 0.89
    ]
    matrix_metadata = [
        matrix_metadata_row(resource)
        for resource in manifest["resources"]
        if resource.get("source_type") == "matrix"
    ]

    output = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "resource_date_violations": resource_date_violations,
        "factor_pool": feature_pack["factor_pool"],
        "market_state": feature_pack["market_state"],
        "value_style_state": feature_pack["style_state"]["styles"]["value"],
        "matrix_metadata_audit": matrix_metadata,
        "top_value_category": value_rows[:20],
        "top_value_affine_all_categories": value_affine_rows[:30],
        "candidate_metrics": {
            code: next(row for row in rows if row["factor"] == code)
            for code in [
                "EP_OLS_TTM",
                "EP_LOG_OLS_RESID",
                "BP_LOG_OLS_RESID",
                "DIVIDEND_RATE",
                "ABCM_V3_LONG",
                "BP_MRQ_PCT_1Y",
                "RECON_PB_ROE",
                "VALUE_BLEND",
                "QUALITY_VALUE_BLEND",
            ]
            if any(row["factor"] == code for row in rows)
        },
    }

    (WORKSPACE / "value_research_screen.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (WORKSPACE / "value_factor_screen.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
