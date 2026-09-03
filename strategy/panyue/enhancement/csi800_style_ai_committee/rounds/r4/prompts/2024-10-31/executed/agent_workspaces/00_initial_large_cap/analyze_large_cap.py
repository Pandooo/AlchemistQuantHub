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
import math
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "pyproject.toml").exists())
ASOF = pd.Timestamp("2024-10-30")
START = "2023-10-01"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-10-31.json"
OUTPUT = Path(__file__).with_name("large_cap_analysis.json")


def finite(x):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def window_metric(summary, window, key, sub="ic_series"):
    try:
        return finite(summary["analysis"][sub]["windows"][str(window)][key])
    except Exception:
        return None


def drawdown_metric(summary, window, key="group_top_relative_drawdown"):
    try:
        return finite(summary["analysis"]["drawdown"]["windows"][str(window)][key])
    except Exception:
        return None


def max_drawdown(nav):
    nav = pd.Series(nav).dropna()
    if nav.empty:
        return None
    peak = nav.cummax()
    dd = nav / peak - 1.0
    return finite(dd.min())


def trailing_style_return(close, symbols, dates, window):
    if len(dates) <= window:
        return None
    win_dates = dates[-(window + 1) :]
    px = close.reindex(index=win_dates, columns=list(symbols)).ffill()
    rets = px.pct_change().replace([np.inf, -np.inf], np.nan).mean(axis=1).dropna()
    if rets.empty:
        return None
    nav = (1.0 + rets).cumprod()
    return {
        "cum_return": finite(nav.iloc[-1] - 1.0),
        "ann_vol": finite(rets.std(ddof=0) * np.sqrt(252)),
        "max_drawdown": max_drawdown(nav),
        "n_symbols": int(len(symbols)),
        "rows": int(len(rets)),
    }


def corr_row(a, b):
    df = pd.concat([a, b], axis=1, keys=["score", "size"]).replace([np.inf, -np.inf], np.nan).dropna()
    if len(df) < 50:
        return np.nan
    return df["score"].corr(df["size"], method="spearman")


def factor_size_corr(path, size_panel, universe_panel, current_symbols, max_rows=140):
    try:
        cols = [c for c in current_symbols]
        score = pd.read_parquet(path, columns=cols)
    except Exception:
        score = pd.read_parquet(path)
        score = score.reindex(columns=current_symbols)
    if not isinstance(score.index, pd.DatetimeIndex):
        score.index = pd.to_datetime(score.index)
    score = score.loc[score.index <= ASOF].tail(max_rows)
    common_dates = score.index.intersection(size_panel.index).intersection(universe_panel.index)
    vals = []
    for dt in common_dates:
        members = universe_panel.loc[dt].reindex(current_symbols)
        members = members[members == 1].index.tolist()
        if len(members) < 300:
            members = current_symbols
        vals.append((dt, corr_row(score.loc[dt, members], size_panel.loc[dt, members])))
    s = pd.Series({dt: v for dt, v in vals}).dropna()
    if s.empty:
        return {"latest": None, "mean_20": None, "mean_60": None, "mean_120": None, "std_60": None, "trend_20_vs_prev20": None, "rows": 0}
    prev20 = s.iloc[-40:-20].mean() if len(s) >= 40 else np.nan
    last20 = s.iloc[-20:].mean() if len(s) >= 20 else s.mean()
    return {
        "latest": finite(s.iloc[-1]),
        "mean_20": finite(last20),
        "mean_60": finite(s.iloc[-60:].mean()),
        "mean_120": finite(s.iloc[-120:].mean()),
        "std_60": finite(s.iloc[-60:].std(ddof=0)),
        "trend_20_vs_prev20": finite(last20 - prev20) if math.isfinite(prev20) else None,
        "rows": int(len(s)),
    }


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())
    adapter = MatrixAdapter(auto_update=False)

    size = adapter.get_matrix("mkt_cn_eq_stock_barra_cne5_1d_size", T=str(ASOF.date()), start=START, end=str(ASOF.date()), warn_stale=False)
    universe = adapter.get_matrix("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member", T=str(ASOF.date()), start=START, end=str(ASOF.date()), warn_stale=False)
    close = adapter.get_matrix("ricequant_cn_eq_stock_quote_1d_close", T=str(ASOF.date()), start=START, end=str(ASOF.date()), warn_stale=False)

    dates = close.index[close.index <= ASOF]
    last_universe = universe.loc[universe.index <= ASOF].iloc[-1]
    current_symbols = last_universe[last_universe == 1].index.tolist()
    last_size = size.loc[size.index <= ASOF].iloc[-1].reindex(current_symbols).dropna()
    q20 = last_size.quantile(0.2)
    q80 = last_size.quantile(0.8)
    top = last_size[last_size >= q80].index.tolist()
    bottom = last_size[last_size <= q20].index.tolist()

    style_perf = {}
    for w in [20, 60, 120, 252]:
        top_ret = trailing_style_return(close, top, dates, w)
        bottom_ret = trailing_style_return(close, bottom, dates, w)
        if top_ret and bottom_ret:
            style_perf[str(w)] = {
                "large_top_size": top_ret,
                "small_bottom_size": bottom_ret,
                "large_minus_small_cum_return": finite(top_ret["cum_return"] - bottom_ret["cum_return"]),
                "large_minus_small_ann_vol_proxy": finite(top_ret["ann_vol"] - bottom_ret["ann_vol"]),
            }

    cache_by_factor = {
        r["name"]: ROOT / r["path"]
        for r in rm["resources"]
        if r.get("source_type") == "factor_cache" and "path" in r
    }

    rows = []
    summaries = fp["factor_summaries"]
    for code, s in summaries.items():
        sx = s.get("style_exposure") or {}
        row = {
            "factor": code,
            "display_name": s.get("display_name"),
            "category": s.get("category"),
            "score_path": s.get("score_path"),
            "status": s.get("status"),
            "latest_non_null": s.get("latest_non_null"),
            "style_size_latest": finite(sx.get("size")),
            "style_beta_latest": finite(sx.get("beta")),
            "style_growth_latest": finite(sx.get("growth")),
            "style_earnings_yield_latest": finite(sx.get("earnings_yield")),
            "style_value_btop_latest": finite(sx.get("value_btop")),
            "ic_latest": finite(((s.get("analysis") or {}).get("ic_series") or {}).get("latest")),
            "ic_mean_20": window_metric(s, 20, "mean"),
            "ic_mean_60": window_metric(s, 60, "mean"),
            "ic_mean_120": window_metric(s, 120, "mean"),
            "ic_ir_20": window_metric(s, 20, "ir"),
            "ic_ir_60": window_metric(s, 60, "ir"),
            "ic_ir_120": window_metric(s, 120, "ir"),
            "drawdown_20": drawdown_metric(s, 20),
            "drawdown_60": drawdown_metric(s, 60),
            "drawdown_120": drawdown_metric(s, 120),
            "coverage_20": finite(((s.get("windows") or {}).get("20") or {}).get("coverage")),
            "coverage_60": finite(((s.get("windows") or {}).get("60") or {}).get("coverage")),
            "coverage_120": finite(((s.get("windows") or {}).get("120") or {}).get("coverage")),
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    exposure_dist = {
        "count_with_size_exposure": int(df["style_size_latest"].notna().sum()),
        "positive_size_exposure_count": int((df["style_size_latest"] > 0).sum()),
        "negative_size_exposure_count": int((df["style_size_latest"] < 0).sum()),
        "top_positive_by_feature_pack": df.sort_values("style_size_latest", ascending=False).head(20).to_dict("records"),
        "top_negative_by_feature_pack": df.sort_values("style_size_latest", ascending=True).head(20).to_dict("records"),
    }

    preselect = df[
        (df["status"] == "ok")
        & df["style_size_latest"].notna()
        & (df["style_size_latest"] > 0.05)
        & (df["coverage_60"].fillna(0) > 0.95)
    ].copy()
    preselect["recent_ic_score"] = preselect[["ic_mean_20", "ic_mean_60", "ic_mean_120"]].fillna(0).dot([0.45, 0.35, 0.20])
    preselect["rank_hint"] = (
        preselect["style_size_latest"].fillna(0) * 0.45
        + preselect["recent_ic_score"].fillna(0) * 1.5
        + preselect["ic_ir_60"].fillna(0) * 0.05
        + preselect["drawdown_60"].fillna(-1).clip(lower=-1, upper=0) * 0.05
    )
    preselect = preselect.sort_values("rank_hint", ascending=False).head(45)

    corr_rows = []
    for _, row in preselect.iterrows():
        code = row["factor"]
        path = cache_by_factor.get(code)
        corr = factor_size_corr(path, size, universe, current_symbols) if path and path.exists() else {}
        rec = row.to_dict()
        rec.update({f"size_corr_{k}": v for k, v in corr.items()})
        corr_rows.append(rec)

    corr_df = pd.DataFrame(corr_rows)
    if not corr_df.empty:
        corr_df["large_cap_candidate_score"] = (
            corr_df["size_corr_mean_60"].fillna(corr_df["style_size_latest"]).fillna(0) * 0.40
            + corr_df["style_size_latest"].fillna(0) * 0.20
            + corr_df["ic_mean_20"].fillna(0) * 0.20
            + corr_df["ic_mean_60"].fillna(0) * 0.15
            + corr_df["ic_ir_60"].fillna(0) * 0.03
            + corr_df["drawdown_20"].fillna(-0.5).clip(lower=-0.7, upper=0) * 0.02
        )
        corr_df = corr_df.sort_values("large_cap_candidate_score", ascending=False)

    out = {
        "asof_date": str(ASOF.date()),
        "current_universe_count": int(len(current_symbols)),
        "current_size_snapshot": {
            "mean": finite(last_size.mean()),
            "median": finite(last_size.median()),
            "q20": finite(q20),
            "q80": finite(q80),
            "top_size_count": int(len(top)),
            "bottom_size_count": int(len(bottom)),
        },
        "trailing_size_style_performance": style_perf,
        "feature_pack_style_state_large_cap": fp["style_state"]["styles"]["large_cap"],
        "feature_pack_market_state": fp["market_state"],
        "factor_size_exposure_distribution": exposure_dist,
        "large_cap_candidate_table": corr_df.head(25).replace({np.nan: None}).to_dict("records") if not corr_df.empty else [],
        "large_cap_reject_table": df.sort_values("style_size_latest", ascending=True).head(15).replace({np.nan: None}).to_dict("records"),
        "resource_manifest_hash_observed": rm.get("resource_manifest_hash"),
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "data_gaps": [
            "stock close matrix is unadjusted, so trailing top-size vs bottom-size return is a style proxy rather than clean total-return attribution",
            "feature pack excludes benchmark weights and full factor-correlation snapshot by design; factor-factor correlation is deferred to post_selection_diagnostics",
        ],
    }
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
