import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import json
from pathlib import Path

import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-02-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-02-29.json"
OUT = Path(__file__).with_name("growth_research_tables.json")


def load_factor_items(feature_pack):
    raw = feature_pack["factor_summaries"]
    if isinstance(raw, dict):
        raw = [raw[k] for k in sorted(raw.keys(), key=lambda x: int(x) if str(x).isdigit() else str(x))]
    items = []
    for item in raw:
        if "key" in item and "value" in item:
            row = dict(item["value"])
            row["factor_code"] = item.get("key", row.get("factor_code"))
        else:
            row = dict(item)
        items.append(row)
    return items


def metrics(row):
    ic = row.get("analysis", {}).get("ic_series", {}).get("windows", {})
    dd = row.get("analysis", {}).get("drawdown", {}).get("windows", {})
    style = row.get("style_exposure", {})
    def w(win, key, default=None):
        return (ic.get(str(win)) or {}).get(key, default)
    return {
        "factor": row.get("factor_code"),
        "display_name": row.get("display_name"),
        "category": row.get("category"),
        "coverage_20": (row.get("windows", {}).get("20") or {}).get("coverage"),
        "non_null": row.get("latest_non_null"),
        "last_date": row.get("last_observed_date"),
        "ic_latest": row.get("analysis", {}).get("ic_series", {}).get("latest"),
        "ic20_mean": w(20, "mean"),
        "ic20_ir": w(20, "ir"),
        "ic60_mean": w(60, "mean"),
        "ic60_ir": w(60, "ir"),
        "ic120_mean": w(120, "mean"),
        "ic120_ir": w(120, "ir"),
        "dd_top_60": (dd.get("60") or {}).get("group_top_relative_drawdown"),
        "dd_ls_60": (dd.get("60") or {}).get("long_short_drawdown"),
        "exposure_growth": style.get("growth"),
        "exposure_beta": style.get("beta"),
        "exposure_size": style.get("size"),
        "exposure_earnings_yield": style.get("earnings_yield"),
        "exposure_btop": style.get("value_btop"),
        "score_path": row.get("score_path"),
        "source_path": row.get("source_path"),
    }


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    factors = [metrics(row) for row in load_factor_items(feature_pack)]

    growth = [r for r in factors if r["category"] == "growth"]
    non_price_growth = [
        r for r in growth
        if r["coverage_20"] is not None and r["coverage_20"] >= 0.90
        and r["last_date"] <= feature_pack["asof_date"]
    ]
    ranked = sorted(
        non_price_growth,
        key=lambda r: (
            (r["ic60_mean"] or -99),
            (r["ic20_mean"] or -99),
            (r["ic120_mean"] or -99),
            -(abs(r["dd_top_60"] or 0)),
        ),
        reverse=True,
    )

    by_factor = {r["factor"]: r for r in factors}
    selected_names = [
        "SUE",
        "ROE_TTM_YOY",
        "SUE_2ND",
        "FORECAST_NP_YOY_FY1",
        "RECON_QUART_NP_YOY",
        "CON_FORECAST_NP_3MCHG",
        "EPS_ACCELERATION",
        "NP_TTM_ACCELERATION",
        "NP_TTM_YOY",
        "FORECAST_OP_YOY_FY1",
        "UMR_1M",
        "WINRATE_1M",
    ]

    resources = manifest["resources"]
    resource_counts = {}
    for r in resources:
        resource_counts[r["source_type"]] = resource_counts.get(r["source_type"], 0) + 1

    asof = feature_pack["asof_date"]
    adapter = MatrixAdapter(auto_update=False)
    start = "2023-02-01"
    growth_exp = adapter.get_matrix(
        "mkt_cn_eq_stock_barra_cne5_1d_growth",
        T=asof,
        start=start,
        end=asof,
        warn_stale=False,
    )
    close = adapter.get_matrix(
        "ricequant_cn_eq_stock_quote_1d_close",
        T=asof,
        start=start,
        end=asof,
        warn_stale=False,
    )
    member = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        T=asof,
        start=start,
        end=asof,
        warn_stale=False,
    )

    common_dates = growth_exp.index.intersection(close.index).intersection(member.index)
    growth_exp = growth_exp.loc[common_dates]
    close = close.loc[common_dates]
    member = member.loc[common_dates]
    style_trailing = {}
    for window in (20, 60, 120, 252):
        if len(common_dates) <= window:
            continue
        start_date = common_dates[-window - 1]
        end_date = common_dates[-1]
        universe_mask = member.loc[start_date].fillna(0) > 0
        exp = growth_exp.loc[start_date].where(universe_mask).dropna()
        if exp.empty:
            continue
        top_names = exp[exp >= exp.quantile(0.8)].index
        bot_names = exp[exp <= exp.quantile(0.2)].index
        close_start = close.loc[start_date]
        close_end = close.loc[end_date]
        returns = (close_end / close_start - 1.0).replace([float("inf"), -float("inf")], pd.NA)
        top_ret = returns.reindex(top_names).dropna().mean()
        bot_ret = returns.reindex(bot_names).dropna().mean()
        bench_ret = returns.where(universe_mask).dropna().mean()
        style_trailing[str(window)] = {
            "start_date": str(pd.Timestamp(start_date).date()),
            "end_date": str(pd.Timestamp(end_date).date()),
            "top_growth_equal_weight_return": None if pd.isna(top_ret) else float(top_ret),
            "bottom_growth_equal_weight_return": None if pd.isna(bot_ret) else float(bot_ret),
            "top_minus_bottom_return": None if pd.isna(top_ret) or pd.isna(bot_ret) else float(top_ret - bot_ret),
            "top_minus_benchmark_return": None if pd.isna(top_ret) or pd.isna(bench_ret) else float(top_ret - bench_ret),
            "top_count": int(len(top_names)),
            "bottom_count": int(len(bot_names)),
        }

    out = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "growth_style_state": feature_pack["style_state"]["styles"]["growth"],
        "growth_style_trailing_returns": style_trailing,
        "factor_pool": feature_pack["factor_pool"],
        "resource_counts": resource_counts,
        "top_growth_by_ic": ranked[:20],
        "selected_watchlist": {name: by_factor.get(name) for name in selected_names if name in by_factor},
        "stale_growth_factors": [
            r for r in growth if r["last_date"] < feature_pack["asof_date"]
        ],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
