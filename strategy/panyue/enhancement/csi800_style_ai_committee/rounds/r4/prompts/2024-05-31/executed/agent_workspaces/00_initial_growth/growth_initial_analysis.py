import csv
import json
import math
from pathlib import Path


FEATURE_PACK = Path(
    "strategy/research/panyue/enhancement/csi800_style_ai_committee/"
    "rounds/r4/feature_packs/2024-05-31.json"
)
RESOURCE_MANIFEST = Path(
    "strategy/research/panyue/enhancement/csi800_style_ai_committee/"
    "rounds/r4/resource_manifests/2024-05-31.json"
)
WORKSPACE = Path(
    "strategy/research/panyue/enhancement/csi800_style_ai_committee/"
    "rounds/r4/prompts/2024-05-31/executed/agent_workspaces/00_initial_growth"
)


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def get_window_metric(summary, section, window, key):
    return (
        summary.get("analysis", {})
        .get(section, {})
        .get("windows", {})
        .get(str(window), {})
        .get(key)
    )


def factor_row(code, summary):
    exposure = summary.get("style_exposure") or {}
    ic20 = get_window_metric(summary, "ic_series", 20, "mean")
    ic60 = get_window_metric(summary, "ic_series", 60, "mean")
    ic120 = get_window_metric(summary, "ic_series", 120, "mean")
    ir20 = get_window_metric(summary, "ic_series", 20, "ir")
    ir60 = get_window_metric(summary, "ic_series", 60, "ir")
    ir120 = get_window_metric(summary, "ic_series", 120, "ir")
    dd20 = get_window_metric(summary, "drawdown", 20, "group_top_relative_drawdown")
    lsdd20 = get_window_metric(summary, "drawdown", 20, "long_short_drawdown")
    values = [v for v in (ic20, ic60, ic120) if finite(v)]
    ic_avg = sum(values) / len(values) if values else None
    ic_consistent = all(finite(v) and v > 0 for v in (ic20, ic60, ic120))
    risk_penalty = 0.0
    for dd in (dd20, lsdd20):
        if finite(dd):
            risk_penalty += max(0.0, abs(dd) - 0.15)
    category_bonus = 0.08 if summary.get("category") == "growth" else 0.0
    growth_exp = exposure.get("growth")
    growth_exp_score = growth_exp if finite(growth_exp) else 0.0
    value_mismatch = abs(exposure.get("earnings_yield") or 0.0) + abs(exposure.get("value_btop") or 0.0)
    size_mismatch = abs(exposure.get("size") or 0.0)
    ic_score = (ic20 or 0.0) * 0.45 + (ic60 or 0.0) * 0.35 + (ic120 or 0.0) * 0.20
    style_score = category_bonus + 0.30 * growth_exp_score - 0.05 * max(0.0, value_mismatch - 0.35) - 0.03 * max(
        0.0, size_mismatch - 0.35
    )
    score = ic_score + style_score - 0.20 * risk_penalty
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "status": summary.get("status"),
        "latest_non_null": summary.get("latest_non_null"),
        "n_symbols": summary.get("n_symbols"),
        "last_observed_date": summary.get("last_observed_date"),
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
        "growth_exp": growth_exp,
        "beta_exp": exposure.get("beta"),
        "size_exp": exposure.get("size"),
        "earnings_yield_exp": exposure.get("earnings_yield"),
        "value_btop_exp": exposure.get("value_btop"),
        "ic20": ic20,
        "ic60": ic60,
        "ic120": ic120,
        "ir20": ir20,
        "ir60": ir60,
        "ir120": ir120,
        "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
        "dd20_top_rel": dd20,
        "dd20_long_short": lsdd20,
        "ic_avg": ic_avg,
        "ic_consistent_positive": ic_consistent,
        "screen_score": score,
    }


def main():
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    rows = [factor_row(code, summary) for code, summary in feature["factor_summaries"].items()]
    rows.sort(key=lambda r: r["screen_score"], reverse=True)

    growth_rows = [r for r in rows if r["category"] == "growth"]
    growth_rows.sort(key=lambda r: r["screen_score"], reverse=True)

    eligible_growth = [
        r
        for r in growth_rows
        if r["status"] == "ok"
        and (r["latest_non_null"] or 0) >= 700
        and r["ic_consistent_positive"]
        and (r["ic20"] or 0) >= 0.08
        and (r["ic60"] or 0) >= 0.04
    ]
    eligible_growth.sort(key=lambda r: r["screen_score"], reverse=True)

    positive_growth_exposure = [
        r
        for r in rows
        if (r["growth_exp"] or 0) > 0
        and r["ic_consistent_positive"]
        and (r["latest_non_null"] or 0) >= 700
    ]
    positive_growth_exposure.sort(key=lambda r: r["screen_score"], reverse=True)

    style = feature["style_state"]["styles"]["growth"]["inputs"]["growth"]
    market = feature["market_state"]
    style_windows = style["cross_section_mean_windows"]
    style_state_summary = {
        "asof_date": feature["asof_date"],
        "rebalance_date": feature["rebalance_date"],
        "universe": feature["universe"],
        "growth_latest_mean": style["latest_cross_section"]["mean"],
        "growth_benchmark_weighted_mean": style["benchmark_weighted_mean"],
        "growth_percentile_1y": style["cross_section_mean_percentile_1y"],
        "growth_last_vs_20d_mean": style["latest_cross_section"]["mean"] - style_windows["20"]["mean"],
        "growth_last_vs_60d_mean": style["latest_cross_section"]["mean"] - style_windows["60"]["mean"],
        "growth_last_vs_120d_mean": style["latest_cross_section"]["mean"] - style_windows["120"]["mean"],
        "benchmark_returns": market["returns"]["benchmark"],
        "fed_model": market["fed_model"],
        "index_indicators": market["index_indicators"],
        "turnover": market["turnover"],
        "industry_top_returns": market["industry"].get("top_industry_returns"),
    }

    resource_hash_mismatch = {
        "prompt_summary_hash": "8c2f8f6b47a8e97c6e20caad9ba96324b58713af2dd350fbcd31a9fcbe86c6fc",
        "actual_manifest_hash": manifest.get("resource_manifest_hash"),
        "is_mismatch": manifest.get("resource_manifest_hash")
        != "8c2f8f6b47a8e97c6e20caad9ba96324b58713af2dd350fbcd31a9fcbe86c6fc",
    }

    matrix_roles = {
        "growth",
        "beta",
        "size",
        "earnings_yield",
        "value_btop",
        "turnover_month",
        "universe",
        "stock_close",
        "index_close",
        "dividend_yield_ttm",
        "pe_ttm",
        "pb_lf",
        "pb_ttm",
        "rf_yield_curve",
        "industry_zx1",
    }
    matrix_meta = [
        {
            "role": r.get("role"),
            "name": r.get("name"),
            "metadata_md": r.get("metadata_md"),
            "max_observed_date": r.get("max_observed_date"),
            "metadata_exists": Path(r.get("metadata_md", "")).exists(),
        }
        for r in manifest["resources"]
        if r.get("source_type") == "matrix" and r.get("role") in matrix_roles
    ]
    matrix_meta.sort(key=lambda r: r["role"])

    for filename, table in [
        ("growth_factor_screen.csv", growth_rows),
        ("growth_factor_eligible.csv", eligible_growth),
        ("positive_growth_exposure_screen.csv", positive_growth_exposure),
        ("all_factor_screen.csv", rows),
    ]:
        with (WORKSPACE / filename).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(table)

    summary = {
        "research_questions": [
            "CNE5 growth style itself在2024-05-30是否处于可加风险预算状态",
            "全标准因子池中哪些因子同时具备成长语义、正向近期IC和可接受风险",
            "哪些高IC因子其实是价值、盈利质量、规模或短期价格噪音, 不应由growth研究员主推",
            "本期宏观估值、FED、换手和行业状态是否支持进攻型成长或更偏防守型稳定成长",
        ],
        "style_state_summary": style_state_summary,
        "resource_hash_mismatch": resource_hash_mismatch,
        "matrix_metadata_audit": matrix_meta,
        "top_growth_category": eligible_growth[:20],
        "top_positive_growth_exposure": positive_growth_exposure[:20],
        "top_all_factors": rows[:20],
        "data_gaps": [
            "feature_pack提供行业代码及行业收益排序, 但未提供行业名称映射, 无法判断成长行业景气归因",
            "feature_pack提供CNE5 growth暴露的水平与分位, 但未提供growth风格收益序列, 只能用暴露状态和因子IC间接判断风格赔率",
            "OP_TTM_YOY当期latest_non_null为0, 即使历史IC为正也不适合作为本期候选",
        ],
    }
    (WORKSPACE / "analysis_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))

    with (WORKSPACE / "matrix_metadata_audit.txt").open("w") as f:
        for item in matrix_meta:
            f.write(
                f"{item['role']} | {item['name']} | {item['metadata_md']} | "
                f"max_observed={item['max_observed_date']} | exists={item['metadata_exists']}\\n"
            )

    print(json.dumps(summary, ensure_ascii=False, indent=2)[:12000])


if __name__ == "__main__":
    main()
