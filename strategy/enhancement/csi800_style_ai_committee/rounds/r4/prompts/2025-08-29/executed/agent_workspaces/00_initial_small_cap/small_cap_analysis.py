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
ASOF = pd.Timestamp("2025-08-28")
WORKSPACE = Path(__file__).resolve().parent
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-08-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-08-29.json"


def normalize_symbol(symbol: str) -> str:
    s = str(symbol)
    if s.endswith(".SZ"):
        return s[:-3] + ".XSHE"
    if s.endswith(".SH"):
        return s[:-3] + ".XSHG"
    if s.endswith(".BJ"):
        return s[:-3] + ".BJSE"
    return s


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [normalize_symbol(c) for c in out.columns]
    return out


def flatten_matrix_index(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        frame = df.copy()
        ann = pd.to_datetime(frame.index.get_level_values("ann_date"))
        biz = pd.to_datetime(frame.index.get_level_values("biz_date"))
        frame = frame[(ann <= ASOF) & (biz <= ASOF)]
        frame.index = biz[(ann <= ASOF) & (biz <= ASOF)]
        frame = frame.groupby(level=0).last()
        frame.index.name = "date"
        return frame
    out = df.copy()
    out.index = pd.to_datetime(out.index)
    out = out[out.index <= ASOF]
    out.index.name = "date"
    return out


def asof_row(df: pd.DataFrame) -> pd.Series:
    df = df[df.index <= ASOF]
    return df.iloc[-1]


def safe_float(x):
    if x is None:
        return None
    try:
        if np.isnan(x):
            return None
    except TypeError:
        pass
    return float(x)


def main():
    feature = json.loads(FEATURE_PACK.read_text())
    manifest = json.loads(RESOURCE_MANIFEST.read_text())

    size = normalize_columns(flatten_matrix_index(pd.read_parquet(ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet")))
    universe = normalize_columns(flatten_matrix_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet")))
    close = normalize_columns(flatten_matrix_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet")))
    turnover = normalize_columns(flatten_matrix_index(pd.read_parquet(ROOT / ".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet")))

    universe_row = asof_row(universe).fillna(0)
    symbols = [c for c, v in universe_row.items() if v > 0]
    size_row = asof_row(size).reindex(symbols).dropna()
    symbols = list(size_row.index)

    q_small = size_row.quantile(0.2)
    q_large = size_row.quantile(0.8)
    small_symbols = size_row[size_row <= q_small].index.tolist()
    large_symbols = size_row[size_row >= q_large].index.tolist()

    style_returns = {}
    close_asof = asof_row(close).reindex(symbols)
    valid_close = close.loc[:, close.columns.intersection(symbols)]
    for window in [20, 60, 120, 252]:
        if len(valid_close) <= window:
            continue
        start = valid_close.iloc[-(window + 1)]
        ret = close_asof / start.reindex(symbols) - 1.0
        small = ret.reindex(small_symbols).dropna()
        large = ret.reindex(large_symbols).dropna()
        allu = ret.dropna()
        style_returns[str(window)] = {
            "small_mean": safe_float(small.mean()),
            "large_mean": safe_float(large.mean()),
            "small_minus_large_mean": safe_float(small.mean() - large.mean()),
            "small_median": safe_float(small.median()),
            "large_median": safe_float(large.median()),
            "small_minus_large_median": safe_float(small.median() - large.median()),
            "universe_mean": safe_float(allu.mean()),
            "small_count": int(small.count()),
            "large_count": int(large.count()),
        }

    turnover_stats = {}
    turnover_valid = turnover.loc[:, turnover.columns.intersection(symbols)]
    for window in [1, 20, 60, 120]:
        hist = turnover_valid.tail(window)
        med = hist.median(axis=0, skipna=True)
        turnover_stats[str(window)] = {
            "small_median": safe_float(med.reindex(small_symbols).median()),
            "large_median": safe_float(med.reindex(large_symbols).median()),
            "universe_median": safe_float(med.median()),
            "small_minus_large": safe_float(med.reindex(small_symbols).median() - med.reindex(large_symbols).median()),
        }

    rows = []
    for code, s in feature["factor_summaries"].items():
        exp = s.get("style_exposure") or {}
        analysis = s.get("analysis") or {}
        ic = ((analysis.get("ic_series") or {}).get("windows") or {})
        dd = ((analysis.get("drawdown") or {}).get("windows") or {})

        def icv(w, k):
            return safe_float((ic.get(str(w)) or {}).get(k))

        def ddv(w, k):
            return safe_float((dd.get(str(w)) or {}).get(k))

        size_exp = safe_float(exp.get("size"))
        if size_exp is None:
            continue
        row = {
            "factor": code,
            "display_name": s.get("display_name"),
            "category": s.get("category"),
            "size_exposure": size_exp,
            "beta_exposure": safe_float(exp.get("beta")),
            "growth_exposure": safe_float(exp.get("growth")),
            "value_btop_exposure": safe_float(exp.get("value_btop")),
            "earnings_yield_exposure": safe_float(exp.get("earnings_yield")),
            "ic20_mean": icv(20, "mean"),
            "ic60_mean": icv(60, "mean"),
            "ic120_mean": icv(120, "mean"),
            "ic20_ir": icv(20, "ir"),
            "ic60_ir": icv(60, "ir"),
            "ic120_ir": icv(120, "ir"),
            "top_relative_dd20": ddv(20, "group_top_relative_drawdown"),
            "top_relative_dd60": ddv(60, "group_top_relative_drawdown"),
            "long_short_dd60": ddv(60, "long_short_drawdown"),
            "coverage20": safe_float(((s.get("windows") or {}).get("20") or {}).get("coverage")),
            "score_path": s.get("score_path"),
            "source_path": s.get("source_path"),
        }
        ic60 = row["ic60_mean"] or 0.0
        ic120 = row["ic120_mean"] or 0.0
        ic20 = row["ic20_mean"] or 0.0
        dd60 = row["top_relative_dd60"] or 0.0
        row["screen_score"] = (-min(size_exp, 0.0)) * 1.5 + ic60 * 2.0 + ic120 + ic20 * 0.5 + dd60 * 0.2
        rows.append(row)

    factor_df = pd.DataFrame(rows)
    top_negative_size = factor_df.sort_values("size_exposure").head(30)
    top_screen = factor_df[factor_df["size_exposure"] < 0].sort_values("screen_score", ascending=False).head(40)
    stable_positive = factor_df[
        (factor_df["size_exposure"] < -0.05)
        & (factor_df["ic60_mean"] > 0)
        & (factor_df["ic120_mean"] > 0)
        & (factor_df["ic20_mean"] > -0.03)
    ].sort_values(["ic60_mean", "size_exposure"], ascending=[False, True]).head(40)

    selected_for_corr = [
        "SM_MKT_CAP",
        "MKT_CAP",
        "OVERNIGHT_CORR_COMBINED",
        "REVERSE_6M",
        "REVERSE_6M_NONLIMIT",
        "COMPOSITE_CSP",
        "KURAMOTO_SYNC_COS",
        "AMOUNT_1M",
        "AMOUNT_MONTHEND",
        "HOLDER_NUMBER",
        "WINRATE_2M",
        "QUALITY_VALUE_BLEND",
        "AOG",
    ]
    rolling_corr = {}
    common_dates = list(size.index[size.index <= ASOF])[-120:]
    for code in selected_for_corr:
        summary = feature["factor_summaries"].get(code)
        if not summary:
            continue
        score_path = summary.get("score_path")
        if not score_path:
            continue
        scores = pd.read_parquet(ROOT / score_path)
        scores.index = pd.to_datetime(scores.index)
        scores = scores[scores.index <= ASOF]
        vals = []
        for dt in common_dates:
            if dt not in scores.index or dt not in size.index or dt not in universe.index:
                continue
            u = universe.loc[dt].fillna(0)
            syms = [c for c, v in u.items() if v > 0]
            sx = size.loc[dt].reindex(syms)
            fx = scores.loc[dt].reindex(syms)
            sample = pd.concat([fx.rename("factor"), sx.rename("size")], axis=1).dropna()
            if len(sample) < 200:
                continue
            vals.append(
                {
                    "date": dt.strftime("%Y-%m-%d"),
                    "spearman_factor_vs_size": safe_float(sample["factor"].corr(sample["size"], method="spearman")),
                    "n": int(len(sample)),
                }
            )
        series = pd.Series([v["spearman_factor_vs_size"] for v in vals], dtype="float64")
        rolling_corr[code] = {
            "rows": int(series.count()),
            "latest": safe_float(series.iloc[-1]) if len(series) else None,
            "mean20": safe_float(series.tail(20).mean()),
            "mean60": safe_float(series.tail(60).mean()),
            "mean120": safe_float(series.tail(120).mean()),
            "positive_share120": safe_float((series.tail(120) > 0).mean()) if len(series) else None,
            "negative_share120": safe_float((series.tail(120) < 0).mean()) if len(series) else None,
        }

    output = {
        "asof_date": feature["asof_date"],
        "universe_count": len(symbols),
        "small_bucket_count": len(small_symbols),
        "large_bucket_count": len(large_symbols),
        "style_returns_by_current_size_bucket": style_returns,
        "turnover_by_current_size_bucket": turnover_stats,
        "market_state_extract": {
            "benchmark_returns": feature["market_state"]["returns"]["benchmark"]["return_windows"],
            "benchmark_vol": feature["market_state"]["returns"]["benchmark"]["vol_windows"],
            "turnover_median_percentile_2y": feature["market_state"]["turnover"]["median_turnover_percentile_2y"],
            "fed_spread": feature["market_state"]["fed_model"]["fed_spread"],
            "rf_percentile_5y": feature["market_state"]["fed_model"]["rf_percentile_5y"],
            "pe_ttm_percentile_5y": feature["market_state"]["index_indicators"]["pe_ttm"]["percentile_5y"],
            "total_market_value_percentile_5y": feature["market_state"]["index_indicators"]["total_market_value"]["percentile_5y"],
        },
        "small_cap_style_state": feature["style_state"]["styles"]["small_cap"]["inputs"]["size"],
        "top_negative_size_exposure": top_negative_size.to_dict(orient="records"),
        "top_small_cap_screen": top_screen.to_dict(orient="records"),
        "stable_positive_small_cap_screen": stable_positive.to_dict(orient="records"),
        "rolling_factor_size_spearman": rolling_corr,
        "resource_counts": {
            "manifest_resources": len(manifest["resources"]),
            "factor_summaries": len(feature["factor_summaries"]),
        },
    }

    (WORKSPACE / "small_cap_analysis_results.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    top_screen.to_csv(WORKSPACE / "small_cap_factor_screen.csv", index=False)
    print(json.dumps({
        "wrote": [
            str(WORKSPACE / "small_cap_analysis_results.json"),
            str(WORKSPACE / "small_cap_factor_screen.csv"),
        ],
        "universe_count": len(symbols),
        "small_bucket_count": len(small_symbols),
        "large_bucket_count": len(large_symbols),
        "top_screen": top_screen[["factor", "display_name", "size_exposure", "ic20_mean", "ic60_mean", "ic120_mean", "top_relative_dd60"]].head(8).to_dict(orient="records"),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
