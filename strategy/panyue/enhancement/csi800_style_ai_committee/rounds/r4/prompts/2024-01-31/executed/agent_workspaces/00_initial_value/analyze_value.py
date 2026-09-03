import csv
import json
from pathlib import Path


ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-01-31.json"
OUT_DIR = Path(__file__).resolve().parent


def win(summary, section, window, key, default=None):
    obj = summary.get("analysis", {}).get(section, {}).get("windows", {}).get(window, {})
    return obj.get(key, default)


def get_drawdown(summary, window, key):
    return summary.get("analysis", {}).get("drawdown", {}).get("windows", {}).get(window, {}).get(key)


def factor_row(code, summary):
    exposure = summary.get("style_exposure") or {}
    value_btop = exposure.get("value_btop")
    earnings_yield = exposure.get("earnings_yield")
    value_parts = [x for x in [value_btop, earnings_yield] if isinstance(x, (int, float))]
    value_alignment = sum(value_parts) / len(value_parts) if value_parts else None

    ic20 = win(summary, "ic_series", "20", "mean")
    ic60 = win(summary, "ic_series", "60", "mean")
    ic120 = win(summary, "ic_series", "120", "mean")
    ic_parts = [x for x in [ic20, ic60, ic120] if isinstance(x, (int, float))]
    ic_average = sum(ic_parts) / len(ic_parts) if ic_parts else None

    dd20 = get_drawdown(summary, "20", "group_top_relative_drawdown")
    dd60 = get_drawdown(summary, "60", "group_top_relative_drawdown")
    dd120 = get_drawdown(summary, "120", "group_top_relative_drawdown")
    dd_parts = [x for x in [dd20, dd60, dd120] if isinstance(x, (int, float))]
    worst_top_dd = min(dd_parts) if dd_parts else None

    coverage20 = summary.get("windows", {}).get("20", {}).get("coverage")
    coverage60 = summary.get("windows", {}).get("60", {}).get("coverage")
    coverage120 = summary.get("windows", {}).get("120", {}).get("coverage")
    cov_parts = [x for x in [coverage20, coverage60, coverage120] if isinstance(x, (int, float))]
    min_coverage = min(cov_parts) if cov_parts else None

    return {
        "factor": code,
        "category": summary.get("category"),
        "display_name": summary.get("display_name"),
        "status": summary.get("status"),
        "latest_non_null": summary.get("latest_non_null"),
        "n_symbols": summary.get("n_symbols"),
        "min_coverage": min_coverage,
        "value_btop_exposure": value_btop,
        "earnings_yield_exposure": earnings_yield,
        "value_alignment": value_alignment,
        "growth_exposure": exposure.get("growth"),
        "size_exposure": exposure.get("size"),
        "beta_exposure": exposure.get("beta"),
        "ic20_mean": ic20,
        "ic60_mean": ic60,
        "ic120_mean": ic120,
        "ic_average": ic_average,
        "ic20_ir": win(summary, "ic_series", "20", "ir"),
        "ic60_ir": win(summary, "ic_series", "60", "ir"),
        "ic120_ir": win(summary, "ic_series", "120", "ir"),
        "ic_latest": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
        "top_dd20": dd20,
        "top_dd60": dd60,
        "top_dd120": dd120,
        "worst_top_dd": worst_top_dd,
        "long_short_dd20": get_drawdown(summary, "20", "long_short_drawdown"),
        "long_short_dd60": get_drawdown(summary, "60", "long_short_drawdown"),
        "long_short_dd120": get_drawdown(summary, "120", "long_short_drawdown"),
        "source_path": summary.get("source_path"),
        "score_path": summary.get("score_path"),
    }


def sort_key(row):
    return (
        row["value_alignment"] if row["value_alignment"] is not None else -999,
        row["ic60_mean"] if row["ic60_mean"] is not None else -999,
        row["ic120_mean"] if row["ic120_mean"] is not None else -999,
    )


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    rows = [factor_row(code, summary) for code, summary in feature_pack["factor_summaries"].items()]
    rows = [row for row in rows if row["status"] == "ok"]

    fields = list(rows[0].keys())
    with (OUT_DIR / "factor_style_metrics.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    value_like = [
        row for row in rows
        if row["category"] in {"value", "profit"}
        or (row["value_alignment"] is not None and row["value_alignment"] >= 0.25)
    ]
    positive_value = [
        row for row in value_like
        if row["min_coverage"] is not None and row["min_coverage"] >= 0.95
        and row["value_alignment"] is not None and row["value_alignment"] > 0
        and row["ic20_mean"] is not None and row["ic20_mean"] > 0
        and row["ic60_mean"] is not None and row["ic60_mean"] > 0
        and row["ic120_mean"] is not None and row["ic120_mean"] > 0
    ]
    deep_value = [row for row in rows if row["category"] == "value"]
    quality_profit = [
        row for row in rows
        if row["category"] == "profit"
        and row["min_coverage"] is not None and row["min_coverage"] >= 0.95
        and row["ic60_mean"] is not None and row["ic60_mean"] > 0
        and row["ic120_mean"] is not None and row["ic120_mean"] > 0
    ]

    rejected_deep_value = [
        row for row in deep_value
        if (
            (row["ic20_mean"] is not None and row["ic20_mean"] < 0)
            or (row["ic60_mean"] is not None and row["ic60_mean"] < 0)
            or (row["worst_top_dd"] is not None and row["worst_top_dd"] < -0.20)
        )
    ]

    resource_by_name = {r["name"]: r for r in manifest["resources"]}
    resource_hits = {
        name: resource_by_name.get(name)
        for name in [
            "mkt_cn_eq_stock_barra_cne5_1d_btop",
            "mkt_cn_eq_stock_barra_cne5_1d_earnyild",
            "ricequant_cn_eq_index_indicator_1d_pe_ttm",
            "ricequant_cn_eq_index_indicator_1d_pb_lf",
            "ricequant_cn_eq_index_indicator_1d_dividend_yield_ttm",
            "gild_cn_fi_rate_1d_yield_rate",
            "ricequant_cn_eq_stock_turnover_1d_month",
        ]
    }

    summary = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "style_state_value": feature_pack["style_state"]["styles"]["value"],
        "top_positive_value_like": sorted(positive_value, key=sort_key, reverse=True)[:20],
        "top_value_category_by_alignment": sorted(deep_value, key=sort_key, reverse=True)[:20],
        "top_quality_profit": sorted(quality_profit, key=lambda r: (r["ic60_mean"], r["ic120_mean"]), reverse=True)[:20],
        "rejected_deep_value": sorted(rejected_deep_value, key=lambda r: (r["worst_top_dd"] or 0, r["ic60_mean"] or -999))[:20],
        "resource_hits": resource_hits,
    }
    (OUT_DIR / "value_research_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    main()
