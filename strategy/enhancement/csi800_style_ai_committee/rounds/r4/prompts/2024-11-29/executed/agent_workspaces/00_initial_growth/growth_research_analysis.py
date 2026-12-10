from __future__ import annotations

import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-11-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-11-29.json"
OUTPUT = Path(__file__).with_name("growth_research_summary.json")


def num(value, default=0.0):
    if value is None:
        return default
    if isinstance(value, float) and math.isnan(value):
        return default
    return value


def factor_row(code: str, summary: dict) -> dict:
    ic = summary.get("analysis", {}).get("ic_series", {})
    dd = summary.get("analysis", {}).get("drawdown", {})
    windows = ic.get("windows", {})
    exposure = summary.get("style_exposure") or {}
    score_windows = summary.get("windows", {})
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": summary.get("latest_non_null"),
        "growth_exposure": exposure.get("growth"),
        "size_exposure": exposure.get("size"),
        "earnings_yield_exposure": exposure.get("earnings_yield"),
        "value_btop_exposure": exposure.get("value_btop"),
        "beta_exposure": exposure.get("beta"),
        "ic_latest": ic.get("latest"),
        "ic_last_observed_date": ic.get("last_observed_date"),
        "ic20_mean": windows.get("20", {}).get("mean"),
        "ic20_ir": windows.get("20", {}).get("ir"),
        "ic60_mean": windows.get("60", {}).get("mean"),
        "ic60_ir": windows.get("60", {}).get("ir"),
        "ic120_mean": windows.get("120", {}).get("mean"),
        "ic120_ir": windows.get("120", {}).get("ir"),
        "top_relative_dd20": dd.get("windows", {}).get("20", {}).get("group_top_relative_drawdown"),
        "top_relative_dd60": dd.get("windows", {}).get("60", {}).get("group_top_relative_drawdown"),
        "top_relative_dd120": dd.get("windows", {}).get("120", {}).get("group_top_relative_drawdown"),
        "coverage20": score_windows.get("20", {}).get("coverage"),
        "coverage60": score_windows.get("60", {}).get("coverage"),
        "coverage120": score_windows.get("120", {}).get("coverage"),
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text())
    resource_manifest = json.loads(RESOURCE_MANIFEST.read_text())
    factors = {
        code: factor_row(code, summary)
        for code, summary in feature_pack["factor_summaries"].items()
        if summary.get("status") == "ok"
    }

    for row in factors.values():
        row["growth_value_score"] = (
            0.35 * num(row["growth_exposure"])
            + 0.30 * num(row["ic20_mean"])
            + 0.20 * num(row["ic60_mean"])
            + 0.10 * num(row["ic120_mean"])
            - 0.05 * abs(num(row["beta_exposure"]))
        )

    selected_codes = [
        "NP_Q_YOY_STB_2Y",
        "OP_TTM_YOY_STB_2Y",
        "RECON_QUART_NP_YOY",
        "RECON_DELTA_ROE",
        "FORECAST_NP_YOY_FY2",
    ]
    rejected_codes = [
        "MOMENTUM_2M",
        "MOMENTUM_3M",
        "ROE_PROTECTOR",
        "SUR",
        "FORECAST_OP_YOY_FY2",
        "CON_FORECAST_NP_3MCHG",
        "REVERSE_6M",
    ]

    growth_rank = sorted(
        factors.values(),
        key=lambda r: (num(r["growth_exposure"]), num(r["ic20_mean"])),
        reverse=True,
    )[:20]
    recent_ic_rank = sorted(
        factors.values(),
        key=lambda r: (num(r["ic20_mean"]), num(r["ic60_mean"])),
        reverse=True,
    )[:20]
    balanced_rank = sorted(
        factors.values(),
        key=lambda r: num(r["growth_value_score"]),
        reverse=True,
    )[:20]

    matrix_resources = [
        r for r in resource_manifest["resources"] if r.get("source_type") == "matrix"
    ]
    factor_cache_resources = [
        r for r in resource_manifest["resources"] if r.get("source_type") == "factor_cache"
    ]
    factor_standard_resources = [
        r for r in resource_manifest["resources"] if r.get("source_type") == "factor_standard"
    ]

    result = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack["feature_pack_hash"],
        "resource_manifest_hash_in_file": resource_manifest.get("resource_manifest_hash"),
        "factor_pool": feature_pack["factor_pool"],
        "style_growth": feature_pack["style_state"]["styles"]["growth"],
        "market_state_extract": {
            "returns": feature_pack["market_state"]["returns"],
            "turnover": feature_pack["market_state"]["turnover"],
            "fed_model": feature_pack["market_state"]["fed_model"],
            "index_indicators": feature_pack["market_state"]["index_indicators"],
            "industry_top_returns": feature_pack["market_state"]["industry"].get("top_industry_returns"),
        },
        "candidate_metrics": {code: factors.get(code) for code in selected_codes},
        "rejected_metrics": {code: factors.get(code) for code in rejected_codes},
        "growth_exposure_rank_top20": growth_rank,
        "recent_ic_rank_top20": recent_ic_rank,
        "balanced_growth_rank_top20": balanced_rank,
        "resource_counts": {
            "matrix": len(matrix_resources),
            "factor_cache": len(factor_cache_resources),
            "factor_standard": len(factor_standard_resources),
        },
        "read_paths": [
            str(FEATURE_PACK.relative_to(ROOT)),
            str(RESOURCE_MANIFEST.relative_to(ROOT)),
        ],
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
