from __future__ import annotations

import json
from pathlib import Path


ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "strategy").is_dir() and (parent / "factor").is_dir()
)
WORKSPACE = Path(__file__).resolve().parent
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-11-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-11-28.json"
OUT = WORKSPACE / "value_research_summary.json"


RESEARCH_PLAN = [
    {
        "question": "本期价值风格本身是否值得承担风险预算",
        "method": "读取 feature_pack.style_state.value、market_state.fed_model、market_state.index_indicators、market_state.returns、market_state.turnover。",
        "expected_decision_use": "决定 value 风格整体 overweight/neutral/underweight 以及 style_tilt_suggestion。",
    },
    {
        "question": "全标准因子池中哪些因子同时表达估值便宜与近期有效性",
        "method": "汇总 factor_summaries 的 CNE5 value_btop/earnings_yield 暴露、20/60/120 日 IC、分组相对回撤和覆盖率。",
        "expected_decision_use": "形成 3-5 个价值候选因子，不手工做候选相关性裁决。",
    },
    {
        "question": "哪些价值信号可能是价值陷阱、拥挤或数据覆盖不足",
        "method": "筛查高 value exposure 但近 20 日 IC 为负、long-short/group drawdown 深、latest_non_null 或窗口 coverage 低的因子。",
        "expected_decision_use": "标记 rejected_factors 与候选因子的风险预算上限。",
    },
    {
        "question": "是否需要质量补偿来降低纯估值陷阱风险",
        "method": "在 profit 类因子中筛查正收益率/盈利规模类因子的 value exposure、IC 窗口稳定性和 size/beta 暴露。",
        "expected_decision_use": "为价值组合加入少量质量/经营稳定性候选，交由后续 diagnostics 做相关性和风格冲突检查。",
    },
]


def nz(value: object) -> float:
    return 0.0 if value is None else float(value)


def factor_row(code: str, factor: dict) -> dict:
    analysis = factor.get("analysis") or {}
    ic = ((analysis.get("ic_series") or {}).get("windows") or {})
    dd = ((analysis.get("drawdown") or {}).get("windows") or {})
    exposure = factor.get("style_exposure") or {}
    coverage = [
        ((factor.get("windows") or {}).get(window) or {}).get("coverage", 0.0)
        for window in ("20", "60", "120")
    ]
    value_exposure = (nz(exposure.get("value_btop")) + nz(exposure.get("earnings_yield"))) / 2.0
    score = (
        value_exposure * 0.4
        + nz((ic.get("20") or {}).get("mean")) * 2.0
        + nz((ic.get("60") or {}).get("mean")) * 1.5
        + nz((ic.get("120") or {}).get("mean"))
        + nz((ic.get("20") or {}).get("ir")) * 0.03
        + nz((ic.get("60") or {}).get("ir")) * 0.02
        + nz((ic.get("120") or {}).get("ir")) * 0.01
        + nz((dd.get("20") or {}).get("group_top_relative_drawdown")) * 0.1
    )
    return {
        "factor_code": code,
        "display_name": factor.get("display_name"),
        "category": factor.get("category"),
        "source_path": factor.get("source_path"),
        "score_path": factor.get("score_path"),
        "last_observed_date": factor.get("last_observed_date"),
        "latest_non_null": factor.get("latest_non_null"),
        "n_symbols": factor.get("n_symbols"),
        "coverage_min_20_60_120": min(coverage) if coverage else None,
        "style_exposure": exposure,
        "value_exposure_avg": value_exposure,
        "ic_mean": {
            window: (ic.get(window) or {}).get("mean")
            for window in ("20", "60", "120")
        },
        "ic_ir": {
            window: (ic.get(window) or {}).get("ir")
            for window in ("20", "60", "120")
        },
        "latest_ic_20d": (analysis.get("ic_series") or {}).get("latest"),
        "group_top_relative_drawdown": {
            window: (dd.get(window) or {}).get("group_top_relative_drawdown")
            for window in ("20", "60", "120")
        },
        "long_short_drawdown": {
            window: (dd.get(window) or {}).get("long_short_drawdown")
            for window in ("20", "60", "120")
        },
        "ranking_score_for_research": score,
    }


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    rows = [factor_row(code, factor) for code, factor in feature["factor_summaries"].items()]

    value_rows = [row for row in rows if row["category"] == "value"]
    profit_rows = [row for row in rows if row["category"] == "profit"]
    high_value_rows = [row for row in rows if row["value_exposure_avg"] > 0.2]

    def top(data: list[dict], n: int = 15) -> list[dict]:
        return sorted(data, key=lambda row: row["ranking_score_for_research"], reverse=True)[:n]

    output = {
        "research_plan": RESEARCH_PLAN,
        "feature_pack_identity": {
            "asof_date": feature["asof_date"],
            "rebalance_date": feature["rebalance_date"],
            "feature_pack_hash": feature["feature_pack_hash"],
            "factor_count": len(feature["factor_summaries"]),
        },
        "resource_manifest_identity": {
            "resource_manifest_hash": manifest["resource_manifest_hash"],
            "resource_count": len(manifest["resources"]),
        },
        "style_value_state": feature["style_state"]["styles"]["value"],
        "market_state_selected": {
            "fed_model": feature["market_state"]["fed_model"],
            "index_indicators": {
                key: feature["market_state"]["index_indicators"][key]
                for key in ("pe_ttm", "pb_lf", "pb_ttm", "dividend_yield_ttm")
            },
            "benchmark_returns": feature["market_state"]["returns"]["benchmark"],
            "turnover": feature["market_state"]["turnover"],
            "industry": feature["market_state"]["industry"],
        },
        "factor_rankings": {
            "value_by_research_score": top(value_rows, 20),
            "high_value_exposure_all_categories": top(high_value_rows, 30),
            "profit_positive_recent_ic": top(
                [
                    row
                    for row in profit_rows
                    if nz(row["ic_mean"]["20"]) > 0 and nz(row["ic_mean"]["60"]) > 0
                ],
                20,
            ),
        },
        "candidate_detail": {
            code: next(row for row in rows if row["factor_code"] == code)
            for code in (
                "EP_LOG_OLS_RESID",
                "EP_TTM",
                "SP_LOG_OLS_RESID",
                "OP_Q",
                "EXPECTED_DIVIDEND_YIELD",
            )
        },
        "rejection_detail": {
            code: next(row for row in rows if row["factor_code"] == code)
            for code in (
                "BP_MRQ",
                "BP_LOG_OLS_RESID",
                "DIVIDEND_RATE",
                "CFP_LOG_OLS_RESID",
                "VALUE_BLEND",
                "ROE_TTM",
            )
        },
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
