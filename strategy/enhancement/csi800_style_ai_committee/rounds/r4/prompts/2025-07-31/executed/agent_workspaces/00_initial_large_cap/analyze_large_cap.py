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

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2025-07-30")
WORKSPACE = Path(__file__).resolve().parent
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-07-31.json"


def rq_symbol(col: str) -> str:
    text = str(col)
    if text.endswith(".SZ"):
        return text[:-3] + ".XSHE"
    if text.endswith(".SH"):
        return text[:-3] + ".XSHG"
    if text.endswith(".BJ"):
        return text[:-3] + ".BJSE"
    return text


def normalize_columns(obj):
    obj = obj.copy()
    obj.index = [rq_symbol(x) for x in obj.index]
    return obj


def latest_row(path: str, asof: pd.Timestamp = ASOF) -> pd.Series:
    df = pd.read_parquet(ROOT / path)
    if isinstance(df.index, pd.MultiIndex):
        level0 = pd.to_datetime(df.index.get_level_values(0))
        sub = df.loc[level0 <= asof]
        row = sub.iloc[-1]
    else:
        idx = pd.to_datetime(df.index)
        sub = df.loc[idx <= asof]
        row = sub.iloc[-1]
    row.index = [rq_symbol(x) for x in row.index]
    return row


def load_matrix(path: str) -> pd.DataFrame:
    df = pd.read_parquet(ROOT / path)
    df.columns = [rq_symbol(x) for x in df.columns]
    if isinstance(df.index, pd.MultiIndex):
        df = df.copy()
        df.index = pd.MultiIndex.from_arrays(
            [pd.to_datetime(df.index.get_level_values(0)), pd.to_datetime(df.index.get_level_values(1))],
            names=df.index.names,
        )
    else:
        df.index = pd.to_datetime(df.index)
    return df


def asof_panel_row(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.Series:
    if isinstance(df.index, pd.MultiIndex):
        mask = pd.to_datetime(df.index.get_level_values(0)) <= asof
        return df.loc[mask].iloc[-1]
    return df.loc[df.index <= asof].iloc[-1]


def window_returns(close: pd.DataFrame, windows=(20, 60, 120)) -> dict[str, pd.Series]:
    if isinstance(close.index, pd.MultiIndex):
        level0 = pd.to_datetime(close.index.get_level_values(0))
        close = close.loc[level0 <= ASOF].copy()
        close.index = pd.to_datetime(close.index.get_level_values(-1))
    else:
        close = close.loc[close.index <= ASOF]
    out = {}
    for window in windows:
        last = close.iloc[-1]
        prev = close.iloc[-(window + 1)]
        out[str(window)] = last / prev - 1.0
    return out


def grouped_stats(df: pd.DataFrame, group_col: str) -> list[dict]:
    rows = []
    for group, sub in df.groupby(group_col):
        row = {
            "group": str(group),
            "count": int(len(sub)),
            "size_mean": float(sub["size"].mean()),
            "beta_mean": float(sub["beta"].mean()),
            "growth_mean": float(sub["growth"].mean()),
            "btop_mean": float(sub["btop"].mean()),
            "earn_yield_mean": float(sub["earn_yield"].mean()),
            "turnover_median": float(sub["turnover"].median()),
            "industry_top_share": float(sub["industry"].value_counts(normalize=True, dropna=True).iloc[0])
            if sub["industry"].notna().any()
            else None,
        }
        for w in ["20", "60", "120"]:
            row[f"ret_{w}d_mean"] = float(sub[f"ret_{w}d"].mean())
            row[f"ret_{w}d_median"] = float(sub[f"ret_{w}d"].median())
        rows.append(row)
    return rows


def pick_factor_row(feature_pack: dict) -> pd.DataFrame:
    records = []
    for code, item in feature_pack["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {}).get("windows", {})
        dd = analysis.get("drawdown", {}).get("windows", {})
        style = item.get("style_exposure", {})
        records.append(
            {
                "factor": code,
                "category": item.get("category"),
                "display_name": item.get("display_name"),
                "score_path": item.get("score_path"),
                "source_path": item.get("source_path"),
                "latest_non_null": item.get("latest_non_null"),
                "last_observed_date": item.get("last_observed_date"),
                "size_exp": style.get("size"),
                "beta_exp": style.get("beta"),
                "growth_exp": style.get("growth"),
                "btop_exp": style.get("value_btop"),
                "ey_exp": style.get("earnings_yield"),
                "ic20": ic.get("20", {}).get("mean"),
                "ic60": ic.get("60", {}).get("mean"),
                "ic120": ic.get("120", {}).get("mean"),
                "ir20": ic.get("20", {}).get("ir"),
                "ir60": ic.get("60", {}).get("ir"),
                "ir120": ic.get("120", {}).get("ir"),
                "dd20": dd.get("20", {}).get("group_top_relative_drawdown"),
                "dd60": dd.get("60", {}).get("group_top_relative_drawdown"),
                "dd120": dd.get("120", {}).get("group_top_relative_drawdown"),
            }
        )
    table = pd.DataFrame.from_records(records)
    table["ic_avg_20_60_120"] = table[["ic20", "ic60", "ic120"]].mean(axis=1)
    table["ic_all_positive"] = (table[["ic20", "ic60", "ic120"]] > 0).all(axis=1)
    table["large_cap_candidate_score"] = (
        table["size_exp"].fillna(0) * 0.55
        + table["ic_avg_20_60_120"].fillna(0) * 1.60
        + table["ic_all_positive"].astype(float) * 0.08
        + table["dd20"].clip(lower=-0.5, upper=0).fillna(-0.5) * 0.10
    )
    return table


def profile_factor(code: str, factor_table: pd.DataFrame, base: pd.DataFrame) -> dict:
    row = factor_table.loc[factor_table["factor"] == code].iloc[0].to_dict()
    score = latest_row(row["score_path"]).reindex(base.index)
    valid = base.join(score.rename("score")).dropna(subset=["score"])
    top_n = max(1, int(np.ceil(len(valid) * 0.2)))
    top = valid.nlargest(top_n, "score")
    bottom = valid.nsmallest(top_n, "score")
    result = {
        "factor": code,
        "display_name": row["display_name"],
        "category": row["category"],
        "n_valid": int(len(valid)),
        "top20_n": int(len(top)),
        "feature_size_exp": row["size_exp"],
        "feature_ic20": row["ic20"],
        "feature_ic60": row["ic60"],
        "feature_ic120": row["ic120"],
        "feature_dd20": row["dd20"],
        "top20_size_mean": float(top["size"].mean()),
        "bottom20_size_mean": float(bottom["size"].mean()),
        "top20_beta_mean": float(top["beta"].mean()),
        "top20_growth_mean": float(top["growth"].mean()),
        "top20_btop_mean": float(top["btop"].mean()),
        "top20_earn_yield_mean": float(top["earn_yield"].mean()),
        "top20_turnover_median": float(top["turnover"].median()),
        "top20_industry_top_share": float(top["industry"].value_counts(normalize=True, dropna=True).iloc[0])
        if top["industry"].notna().any()
        else None,
    }
    for w in ["20", "60", "120"]:
        result[f"top20_ret_{w}d_mean"] = float(top[f"ret_{w}d"].mean())
        result[f"bottom20_ret_{w}d_mean"] = float(bottom[f"ret_{w}d"].mean())
    return result


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    close = load_matrix(".data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet")
    member = latest_row(".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet")
    size = latest_row(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet")
    beta = latest_row(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_beta.parquet")
    btop = latest_row(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_btop.parquet")
    earn = latest_row(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_earnyild.parquet")
    growth = latest_row(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.parquet")
    turnover = latest_row(".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet")
    industry = latest_row(".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet")
    rets = window_returns(close)

    universe = member[member > 0].index
    base = pd.DataFrame(index=universe)
    base["size"] = size.reindex(universe)
    base["beta"] = beta.reindex(universe)
    base["btop"] = btop.reindex(universe)
    base["earn_yield"] = earn.reindex(universe)
    base["growth"] = growth.reindex(universe)
    base["turnover"] = turnover.reindex(universe)
    base["industry"] = industry.reindex(universe)
    for w, ret in rets.items():
        base[f"ret_{w}d"] = ret.reindex(universe)
    base = base.dropna(subset=["size", "ret_20d", "ret_60d", "ret_120d"])
    ranked_size = base["size"].rank(method="first")
    base["size_quintile"] = pd.qcut(ranked_size, 5, labels=["Q1_smallest", "Q2", "Q3", "Q4", "Q5_largest"])
    base["size_decile"] = pd.qcut(ranked_size, 10, labels=[f"D{i}" for i in range(1, 11)])

    factor_table = pick_factor_row(feature_pack)
    positive_stable = factor_table[
        (factor_table["size_exp"] > 0.15)
        & (factor_table["ic_all_positive"])
        & (factor_table["latest_non_null"] >= 760)
    ].sort_values("large_cap_candidate_score", ascending=False)
    high_size_but_weak = factor_table[
        (factor_table["size_exp"] > 0.15)
        & (~factor_table["ic_all_positive"])
    ].sort_values("size_exp", ascending=False)
    misleading_size_names = factor_table[
        factor_table["factor"].isin(["MKT_CAP", "SM_MKT_CAP", "AMOUNT_1M", "AMOUNT_MONTHEND", "QFII_MKTCAP", "NP_Q", "OP_TTM"])
    ].sort_values("size_exp", ascending=False)

    selected = ["RECON_QUART_EP", "RECON_QUART_ROE", "RECON_EPTTM_ZSCORE", "RECON_PB_ROE"]
    rejected = ["QFII_MKTCAP", "NP_Q", "MKT_CAP", "AMOUNT_1M", "LONG_MOMENTUM", "RECON_DIV_YIELD_TTM"]
    profiles = [profile_factor(code, factor_table, base) for code in selected + rejected if code in set(factor_table["factor"])]

    summary = {
        "asof_date": str(ASOF.date()),
        "feature_pack_hash": feature_pack.get("feature_pack_hash"),
        "resource_manifest_hash": manifest.get("resource_manifest_hash"),
        "universe_count_from_membership": int((member > 0).sum()),
        "base_count_after_required_fields": int(len(base)),
        "feature_market_state": {
            "benchmark_returns": feature_pack["market_state"]["returns"]["benchmark"]["return_windows"],
            "benchmark_vol": feature_pack["market_state"]["returns"]["benchmark"]["vol_windows"],
            "turnover_percentile_2y": feature_pack["market_state"]["turnover"]["median_turnover_percentile_2y"],
            "fed_spread": feature_pack["market_state"]["fed_model"]["fed_spread"],
            "rf_percentile_5y": feature_pack["market_state"]["fed_model"]["rf_percentile_5y"],
            "total_market_value_percentile_5y": feature_pack["market_state"]["index_indicators"]["total_market_value"]["percentile_5y"],
            "pe_ttm_percentile_5y": feature_pack["market_state"]["index_indicators"]["pe_ttm"]["percentile_5y"],
        },
        "feature_large_cap_state": feature_pack["style_state"]["styles"]["large_cap"]["inputs"]["size"],
        "size_quintile_stats": grouped_stats(base, "size_quintile"),
        "size_decile_stats": grouped_stats(base, "size_decile"),
        "factor_rank_positive_stable_size": positive_stable[
            [
                "factor",
                "category",
                "display_name",
                "size_exp",
                "ic20",
                "ic60",
                "ic120",
                "dd20",
                "large_cap_candidate_score",
                "score_path",
                "source_path",
            ]
        ].head(25).to_dict(orient="records"),
        "factor_rank_high_size_but_weak_ic": high_size_but_weak[
            [
                "factor",
                "category",
                "display_name",
                "size_exp",
                "ic20",
                "ic60",
                "ic120",
                "dd20",
                "score_path",
                "source_path",
            ]
        ].head(25).to_dict(orient="records"),
        "factor_misleading_or_pure_size_watchlist": misleading_size_names[
            [
                "factor",
                "category",
                "display_name",
                "size_exp",
                "ic20",
                "ic60",
                "ic120",
                "dd20",
                "score_path",
                "source_path",
            ]
        ].to_dict(orient="records"),
        "selected_and_rejected_factor_profiles": profiles,
    }

    (WORKSPACE / "large_cap_analysis.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    factor_table.to_csv(WORKSPACE / "factor_style_screen.csv", index=False)
    pd.DataFrame(summary["size_quintile_stats"]).to_csv(WORKSPACE / "size_quintile_stats.csv", index=False)
    pd.DataFrame(summary["selected_and_rejected_factor_profiles"]).to_csv(
        WORKSPACE / "factor_profile_selected_rejected.csv",
        index=False,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
