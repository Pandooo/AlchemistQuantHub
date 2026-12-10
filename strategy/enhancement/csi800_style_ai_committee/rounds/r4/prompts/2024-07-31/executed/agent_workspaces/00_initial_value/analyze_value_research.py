#!/usr/bin/env python3
"""Value researcher PIT summary for 2024-07-31 committee prompt.

The script intentionally uses only the feature pack and resource manifest,
because the feature pack already contains <= asof_date diagnostics. It does
not open post-asof return, NAV, holding, or backtest result parquet files.
"""

from __future__ import annotations

import json
from pathlib import Path


def find_repo_root(start: Path) -> Path:
    for path in [start, *start.parents]:
        if (path / "README.md").exists() and (path / "strategy").is_dir() and (path / "factor").is_dir():
            return path
    raise RuntimeError(f"cannot locate repo root from {start}")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-07-31.json"
OUT = Path(__file__).with_name("value_research_summary.json")


def _get(dct, *keys, default=None):
    cur = dct
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _window(summary, metric, window, field, default=None):
    return _get(summary, "analysis", metric, "windows", str(window), field, default=default)


def _ic(summary, window, field="mean"):
    return _window(summary, "ic_series", window, field)


def _dd(summary, window, field="group_top_relative_drawdown"):
    return _window(summary, "drawdown", window, field)


def factor_row(code: str, summary: dict) -> dict:
    exp = summary.get("style_exposure", {}) or {}
    latest_non_null = summary.get("latest_non_null") or 0
    n_symbols = summary.get("n_symbols") or 0
    coverage = latest_non_null / n_symbols if n_symbols else None
    ic20 = _ic(summary, 20)
    ic60 = _ic(summary, 60)
    ic120 = _ic(summary, 120)
    dd20 = _dd(summary, 20)
    dd60 = _dd(summary, 60)
    dd120 = _dd(summary, 120)
    value_alignment = (
        0.55 * float(exp.get("value_btop") or 0.0)
        + 0.45 * float(exp.get("earnings_yield") or 0.0)
    )
    stability_score = (
        0.20 * float(ic20 or 0.0)
        + 0.35 * float(ic60 or 0.0)
        + 0.45 * float(ic120 or 0.0)
    )
    drawdown_penalty = abs(float(dd120 or 0.0))
    coverage_penalty = 0.0 if coverage is None else max(0.0, 0.95 - coverage)
    score = value_alignment + 2.0 * stability_score - 0.35 * drawdown_penalty - coverage_penalty
    return {
        "factor": code,
        "category": summary.get("category"),
        "display_name": summary.get("display_name"),
        "coverage": coverage,
        "latest_non_null": latest_non_null,
        "style_exposure": {
            "value_btop": exp.get("value_btop"),
            "earnings_yield": exp.get("earnings_yield"),
            "growth": exp.get("growth"),
            "size": exp.get("size"),
            "beta": exp.get("beta"),
        },
        "ic_mean": {"20": ic20, "60": ic60, "120": ic120},
        "ic_ir": {
            "20": _ic(summary, 20, "ir"),
            "60": _ic(summary, 60, "ir"),
            "120": _ic(summary, 120, "ir"),
        },
        "latest_ic": _get(summary, "analysis", "ic_series", "latest"),
        "drawdown": {"20": dd20, "60": dd60, "120": dd120},
        "long_short_drawdown": {
            "20": _dd(summary, 20, "long_short_drawdown"),
            "60": _dd(summary, 60, "long_short_drawdown"),
            "120": _dd(summary, 120, "long_short_drawdown"),
        },
        "value_alignment": value_alignment,
        "stability_score": stability_score,
        "score": score,
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
        "last_observed_date": summary.get("last_observed_date"),
    }


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    assert fp["asof_date"] == "2024-07-30"
    assert fp["rebalance_date"] == "2024-07-31"

    factors = [factor_row(code, summary) for code, summary in fp["factor_summaries"].items()]
    value_like = [
        row
        for row in factors
        if row["category"] in {"value", "profit"}
        or (row["style_exposure"]["value_btop"] or 0) > 0.25
        or (row["style_exposure"]["earnings_yield"] or 0) > 0.25
    ]
    value_rank = sorted(value_like, key=lambda r: r["score"], reverse=True)
    defensive_rank = sorted(
        value_like,
        key=lambda r: (
            (r["ic_mean"]["120"] or 0)
            + (r["ic_mean"]["60"] or 0)
            + (r["ic_mean"]["20"] or 0)
            - abs(r["drawdown"]["120"] or 0) * 0.5
        ),
        reverse=True,
    )
    rejected_candidates = [
        row
        for row in value_like
        if (row["ic_mean"]["120"] or 0) < 0
        or (row["drawdown"]["120"] is not None and row["drawdown"]["120"] < -0.35)
        or (row["coverage"] is not None and row["coverage"] < 0.75)
    ]

    matrix_resources = [
        {
            "name": r["name"],
            "role": r["role"],
            "metadata_md": r.get("metadata_md"),
            "max_observed_date": r.get("max_observed_date"),
        }
        for r in manifest["resources"]
        if r.get("source_type") == "matrix"
    ]

    result = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "market_state": fp["market_state"],
        "style_state_value": fp["style_state"]["styles"]["value"],
        "style_state_large_cap": fp["style_state"]["styles"]["large_cap"],
        "style_state_growth": fp["style_state"]["styles"]["growth"],
        "factor_pool": fp["factor_pool"],
        "top_value_like_by_score": value_rank[:20],
        "top_value_like_by_defensive_rank": defensive_rank[:20],
        "rejected_value_like_flags": sorted(rejected_candidates, key=lambda r: r["score"])[:20],
        "selected_factor_details": {
            code: next(row for row in factors if row["factor"] == code)
            for code in [
                "EP_TTM",
                "BP_LOG_OLS_RESID",
                "CFP_LOG_OLS_RESID",
                "PB_ROE",
                "QUALITY_VALUE_BLEND",
                "BP_MRQ",
                "BP_MRQ_PCT_1Y",
                "ROE_TTM",
                "CASH_EQUI",
            ]
            if any(row["factor"] == code for row in factors)
        },
        "matrix_resources_used_for_context": matrix_resources,
        "data_gaps": [
            "feature_pack未提供CNE5官方风格收益序列或value因子组合净值, 只能用入库因子IC/分组回撤和暴露状态代理过去1年/半年/季度走势。",
            "feature_pack未提供全候选因子相关性矩阵, 按流程留给post_selection_diagnostics。",
            "行业字段为中信一级代码, 当前pack缺行业名称映射, 行业判断只能引用代码和收益状态。",
            "部分价值因子如CFP_LOG_OLS_RESID覆盖率低于75%, 需在候选中降权或由manager确认覆盖门槛。",
        ],
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
