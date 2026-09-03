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
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-12-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-12-31.json"
ASOF = pd.Timestamp("2024-12-30")


def read_matrix(name: str) -> pd.DataFrame:
    return pd.read_parquet(ROOT / ".data/matrix" / f"{name}.parquet")


def pit(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        ann = pd.to_datetime(df.index.get_level_values("ann_date"))
        out = df.loc[ann <= asof]
        if "biz_date" in out.index.names:
            out = out.droplevel("ann_date")
            out.index = pd.to_datetime(out.index)
            out = out.groupby(level=0).last()
        return out.loc[out.index <= asof]
    idx = pd.to_datetime(df.index)
    out = df.copy()
    out.index = idx
    return out.loc[out.index <= asof]


def row_asof(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.Series:
    p = pit(df, asof)
    return p.loc[p.index.max()]


def qspread_returns(close: pd.DataFrame, size_row: pd.Series, universe: pd.Index, windows=(20, 60, 120, 252)):
    close = pit(close).reindex(columns=universe)
    size = size_row.reindex(universe).dropna()
    q_hi = size.quantile(0.75)
    q_lo = size.quantile(0.25)
    large = size[size >= q_hi].index
    small = size[size <= q_lo].index
    result = {}
    rets = close.pct_change()
    spread_daily = rets[large].mean(axis=1) - rets[small].mean(axis=1)
    for w in windows:
        frame = close.tail(w + 1)
        lr = frame[large].iloc[-1] / frame[large].iloc[0] - 1
        sr = frame[small].iloc[-1] / frame[small].iloc[0] - 1
        sd = spread_daily.tail(w).dropna()
        result[str(w)] = {
            "large_equal_weight_return": float(lr.mean()),
            "small_equal_weight_return": float(sr.mean()),
            "large_minus_small_return": float(lr.mean() - sr.mean()),
            "spread_daily_vol_annualized": float(sd.std() * np.sqrt(252)),
            "spread_positive_day_ratio": float((sd > 0).mean()),
            "n_large": int(len(large)),
            "n_small": int(len(small)),
        }
    return result, large, small


def factor_rows(feature_pack: dict) -> pd.DataFrame:
    rows = []
    for code, s in feature_pack["factor_summaries"].items():
        se = s.get("style_exposure") or {}
        ic = ((s.get("analysis") or {}).get("ic_series") or {})
        wins = ic.get("windows") or {}
        rows.append(
            {
                "factor": code,
                "display": s.get("display_name"),
                "category": s.get("category"),
                "size": se.get("size"),
                "beta": se.get("beta"),
                "growth": se.get("growth"),
                "earnings_yield": se.get("earnings_yield"),
                "value_btop": se.get("value_btop"),
                "latest_ic": ic.get("latest"),
                "ic20_mean": (wins.get("20") or {}).get("mean"),
                "ic60_mean": (wins.get("60") or {}).get("mean"),
                "ic120_mean": (wins.get("120") or {}).get("mean"),
                "score_path": s.get("score_path"),
                "source_path": s.get("source_path"),
                "coverage20": ((s.get("windows") or {}).get("20") or {}).get("coverage"),
            }
        )
    df = pd.DataFrame(rows)
    for col in ["size", "beta", "growth", "earnings_yield", "value_btop", "latest_ic", "ic20_mean", "ic60_mean", "ic120_mean", "coverage20"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["ic_3win_mean"] = df[["ic20_mean", "ic60_mean", "ic120_mean"]].mean(axis=1)
    df["ic_3win_min"] = df[["ic20_mean", "ic60_mean", "ic120_mean"]].min(axis=1)
    return df


def score_size_buckets(feature_pack: dict, candidates: list[str], size_row: pd.Series, universe: pd.Index):
    out = {}
    def to_xq(sym: str) -> str:
        if sym.endswith(".SZ"):
            return sym[:-3] + ".XSHE"
        if sym.endswith(".SH"):
            return sym[:-3] + ".XSHG"
        if sym.endswith(".BJ"):
            return sym[:-3] + ".BJSE"
        return sym

    universe_xq = pd.Index([to_xq(str(x)) for x in universe])
    size = pd.Series(size_row.reindex(universe).to_numpy(), index=universe_xq)
    q_hi = size.quantile(0.75)
    q_lo = size.quantile(0.25)
    large = size[size >= q_hi].index
    small = size[size <= q_lo].index
    for code in candidates:
        s = feature_pack["factor_summaries"][code]
        score_path = ROOT / s["score_path"]
        score = pd.read_parquet(score_path)
        row = row_asof(score).reindex(universe_xq)
        out[code] = {
            "latest_score_large_q_mean": float(row.reindex(large).mean()),
            "latest_score_small_q_mean": float(row.reindex(small).mean()),
            "latest_score_large_minus_small": float(row.reindex(large).mean() - row.reindex(small).mean()),
            "latest_non_null_in_universe": int(row.notna().sum()),
        }
    return out


def main():
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    resource_manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    member = row_asof(read_matrix("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"))
    universe = member[member == 1].index
    size_row = row_asof(read_matrix("mkt_cn_eq_stock_barra_cne5_1d_size"))
    close = read_matrix("ricequant_cn_eq_stock_quote_1d_close")
    turnover_row = row_asof(read_matrix("ricequant_cn_eq_stock_turnover_1d_month"))

    spread, large_names, small_names = qspread_returns(close, size_row, universe)
    turnover = {
        "large_q_median_month_turnover": float(turnover_row.reindex(large_names).median()),
        "small_q_median_month_turnover": float(turnover_row.reindex(small_names).median()),
        "large_q_mean_month_turnover": float(turnover_row.reindex(large_names).mean()),
        "small_q_mean_month_turnover": float(turnover_row.reindex(small_names).mean()),
    }

    fdf = factor_rows(feature_pack)
    positive_size = fdf[fdf["size"] > 0.25].copy()
    positive_size = positive_size.sort_values(["ic_3win_min", "ic_3win_mean", "size"], ascending=False)
    candidates = ["RECON_QUART_EP", "RECON_PB_ROE", "RECON_QUART_ROE", "RECON_DIV_YIELD_TTM", "WINRATE_12M", "QFII_MKTCAP", "MKT_CAP", "SM_MKT_CAP", "VOL_1Y_STD"]
    selected_table = fdf[fdf["factor"].isin(candidates)].sort_values("factor")
    score_buckets = score_size_buckets(feature_pack, [c for c in candidates if c in feature_pack["factor_summaries"]], size_row, universe)

    outputs = {
        "asof_date": str(ASOF.date()),
        "resource_manifest_resources": len(resource_manifest["resources"]),
        "universe_count": int(len(universe)),
        "cne5_size_state": feature_pack["style_state"]["styles"]["large_cap"]["inputs"]["size"],
        "large_vs_small_size_quartile_returns": spread,
        "turnover_by_size_quartile": turnover,
        "market_state": feature_pack["market_state"],
        "positive_size_factor_top20_by_stability": positive_size.head(20).to_dict(orient="records"),
        "candidate_and_reject_factor_table": selected_table.to_dict(orient="records"),
        "candidate_score_size_bucket_check": score_buckets,
    }

    out_path = Path(__file__).with_name("large_cap_value_judgment_results.json")
    out_path.write_text(json.dumps(outputs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
