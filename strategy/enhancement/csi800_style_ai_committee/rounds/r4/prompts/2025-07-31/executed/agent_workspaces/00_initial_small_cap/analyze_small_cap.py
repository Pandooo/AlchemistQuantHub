from __future__ import annotations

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


ROOT = Path.cwd()
ASOF = pd.Timestamp("2025-07-30")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-07-31.json"
OUT_DIR = Path(__file__).resolve().parent

M_UNIVERSE = "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member"
M_CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
M_SIZE = "mkt_cn_eq_stock_barra_cne5_1d_size"
M_TURNOVER = "ricequant_cn_eq_stock_turnover_1d_month"

CANDIDATE_CODES = [
    "SM_MKT_CAP",
    "MKT_CAP",
    "OVERNIGHT_CORR_COMBINED",
    "REVERSE_6M",
    "REVERSE_6M_NONLIMIT",
    "COMPOSITE_CSP",
    "OP_TTM_ACCELERATION",
    "WINRATE_1M",
    "QUALITY_VALUE_BLEND",
    "AMOUNT_1M",
    "MIN_AMOUNT_5D",
    "HOLDER_NUMBER",
]


def safe_float(value):
    if value is None:
        return None
    try:
        value = float(value)
    except Exception:
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def latest_row(df: pd.DataFrame, asof: pd.Timestamp) -> pd.Series:
    df = df.loc[df.index <= asof]
    if df.empty:
        return pd.Series(dtype=float)
    return df.iloc[-1]


def ew_stats(close: pd.DataFrame, columns: list[str], window: int) -> dict[str, float | int | None]:
    sub = close.loc[close.index <= ASOF, columns].tail(window + 1).ffill()
    if len(sub) < 2:
        return {"rows": len(sub), "return": None, "vol_ann": None, "max_drawdown": None}
    rets = sub.pct_change().replace([np.inf, -np.inf], np.nan).mean(axis=1, skipna=True).dropna()
    if rets.empty:
        return {"rows": len(sub), "return": None, "vol_ann": None, "max_drawdown": None}
    nav = (1.0 + rets).cumprod()
    ret = float(nav.iloc[-1] - 1.0)
    vol = float(rets.std(ddof=0) * np.sqrt(252.0)) if len(rets) > 1 else None
    dd = float((nav / nav.cummax() - 1.0).min())
    return {"rows": int(len(rets)), "return": ret, "vol_ann": vol, "max_drawdown": dd}


def rank_factor_rows(feature: dict) -> pd.DataFrame:
    rows = []
    for code, summary in feature["factor_summaries"].items():
        analysis = summary.get("analysis", {})
        icw = analysis.get("ic_series", {}).get("windows", {})
        ddw = analysis.get("drawdown", {}).get("windows", {})
        exp = summary.get("style_exposure") or {}
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
                "size_exposure": safe_float(exp.get("size")),
                "beta_exposure": safe_float(exp.get("beta")),
                "growth_exposure": safe_float(exp.get("growth")),
                "value_btop_exposure": safe_float(exp.get("value_btop")),
                "earnings_yield_exposure": safe_float(exp.get("earnings_yield")),
                "ic20": safe_float((icw.get("20") or {}).get("mean")),
                "ir20": safe_float((icw.get("20") or {}).get("ir")),
                "ic60": safe_float((icw.get("60") or {}).get("mean")),
                "ir60": safe_float((icw.get("60") or {}).get("ir")),
                "ic120": safe_float((icw.get("120") or {}).get("mean")),
                "ir120": safe_float((icw.get("120") or {}).get("ir")),
                "dd20_top": safe_float((ddw.get("20") or {}).get("group_top_relative_drawdown")),
                "dd60_top": safe_float((ddw.get("60") or {}).get("group_top_relative_drawdown")),
                "dd120_top": safe_float((ddw.get("120") or {}).get("group_top_relative_drawdown")),
                "coverage20": safe_float((summary.get("windows", {}).get("20") or {}).get("coverage")),
                "latest_non_null": summary.get("latest_non_null"),
            }
        )
    df = pd.DataFrame(rows)
    df["small_cap_alignment"] = -df["size_exposure"]
    df["recent_ic_blend"] = df[["ic20", "ic60", "ic120"]].fillna(0.0).mul([0.45, 0.35, 0.20]).sum(axis=1)
    df["drawdown_penalty"] = df[["dd20_top", "dd60_top"]].fillna(0.0).min(axis=1).abs()
    df["small_cap_quality_score"] = (
        df["small_cap_alignment"].fillna(0.0) * 0.40
        + df["recent_ic_blend"].fillna(0.0) * 1.75
        - df["drawdown_penalty"].fillna(0.0) * 0.30
    )
    return df


def factor_top_group_diagnostics(feature: dict, universe_symbols: list[str], size_latest: pd.Series, turnover_latest: pd.Series) -> pd.DataFrame:
    rows = []
    for code in CANDIDATE_CODES:
        summary = feature["factor_summaries"].get(code)
        if not summary:
            continue
        path = ROOT / summary["score_path"]
        if not path.exists():
            rows.append({"factor": code, "status": "missing_score_path", "path": str(path)})
            continue
        score = pd.read_parquet(path)
        if not isinstance(score.index, pd.DatetimeIndex):
            score.index = pd.to_datetime(score.index)
        s = latest_row(score, ASOF).reindex(universe_symbols)
        valid = s.dropna()
        if len(valid) < 10:
            rows.append({"factor": code, "status": "too_few_scores", "coverage": float(len(valid) / len(universe_symbols))})
            continue
        n_top = max(1, int(len(valid) * 0.2))
        top_symbols = valid.sort_values(ascending=False).head(n_top).index
        corr_size = valid.rank().corr(size_latest.reindex(valid.index).rank())
        corr_turnover = valid.rank().corr(turnover_latest.reindex(valid.index).rank())
        rows.append(
            {
                "factor": code,
                "status": "ok",
                "coverage": float(len(valid) / len(universe_symbols)),
                "top_count": int(len(top_symbols)),
                "rank_corr_cne5_size": safe_float(corr_size),
                "rank_corr_turnover_month": safe_float(corr_turnover),
                "top_mean_cne5_size": safe_float(size_latest.reindex(top_symbols).mean()),
                "top_median_turnover_month": safe_float(turnover_latest.reindex(top_symbols).median()),
                "universe_mean_cne5_size": safe_float(size_latest.reindex(universe_symbols).mean()),
                "universe_median_turnover_month": safe_float(turnover_latest.reindex(universe_symbols).median()),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    feature = json.loads(FEATURE_PACK.read_text())
    factor_df = rank_factor_rows(feature)

    adapter = MatrixAdapter(code_style="ricequant", auto_update=False)
    start = "2024-06-01"
    universe_panel = adapter.get_matrix(M_UNIVERSE, T=str(ASOF.date()), start=start, end=str(ASOF.date()))
    close_panel = adapter.get_matrix(M_CLOSE, T=str(ASOF.date()), start=start, end=str(ASOF.date()))
    size_panel = adapter.get_matrix(M_SIZE, T=str(ASOF.date()), start=start, end=str(ASOF.date()))
    turnover_panel = adapter.get_matrix(M_TURNOVER, T=str(ASOF.date()), start=start, end=str(ASOF.date()))

    common_last = min(
        latest_row(universe_panel, ASOF).name,
        latest_row(close_panel, ASOF).name,
        latest_row(size_panel, ASOF).name,
        latest_row(turnover_panel, ASOF).name,
    )
    members = latest_row(universe_panel, ASOF)
    members = members[members == 1.0].index.tolist()
    size_latest = latest_row(size_panel, ASOF).reindex(members)
    turnover_latest = latest_row(turnover_panel, ASOF).reindex(members)
    valid_size = size_latest.dropna().sort_values()
    q = max(1, int(len(valid_size) * 0.2))
    small_symbols = valid_size.head(q).index.tolist()
    large_symbols = valid_size.tail(q).index.tolist()

    style_windows = {}
    for w in [20, 60, 120, 252]:
        small = ew_stats(close_panel, small_symbols, w)
        large = ew_stats(close_panel, large_symbols, w)
        rel = None
        if small["return"] is not None and large["return"] is not None:
            rel = float((1.0 + small["return"]) / (1.0 + large["return"]) - 1.0)
        style_windows[str(w)] = {
            "small": small,
            "large": large,
            "small_minus_large_relative": rel,
        }

    style_summary = {
        "asof": str(ASOF.date()),
        "common_last_date": str(pd.Timestamp(common_last).date()),
        "universe_count": int(len(members)),
        "valid_size_count": int(len(valid_size)),
        "small_group_count": int(len(small_symbols)),
        "large_group_count": int(len(large_symbols)),
        "small_group_cne5_size_mean": safe_float(size_latest.reindex(small_symbols).mean()),
        "large_group_cne5_size_mean": safe_float(size_latest.reindex(large_symbols).mean()),
        "small_group_turnover_median": safe_float(turnover_latest.reindex(small_symbols).median()),
        "large_group_turnover_median": safe_float(turnover_latest.reindex(large_symbols).median()),
        "windows": style_windows,
    }

    top_negative_size = factor_df.sort_values("size_exposure").head(40)
    smallcap_positive = factor_df[
        (factor_df["size_exposure"] < -0.05)
        & (factor_df["ic20"] > 0)
        & (factor_df["ic60"] > 0)
        & (factor_df["coverage20"] > 0.89)
    ].sort_values(["small_cap_quality_score", "ic20"], ascending=False)
    stable = factor_df[
        (factor_df["size_exposure"] < -0.05)
        & (factor_df["ic60"] > 0)
        & (factor_df["ic120"] > 0)
        & (factor_df["coverage20"] > 0.89)
    ].sort_values(["small_cap_quality_score", "ic120"], ascending=False)

    diag_df = factor_top_group_diagnostics(feature, members, size_latest, turnover_latest)

    cols = [
        "factor",
        "display_name",
        "category",
        "size_exposure",
        "beta_exposure",
        "ic20",
        "ic60",
        "ic120",
        "ir20",
        "ir60",
        "ir120",
        "dd20_top",
        "dd60_top",
        "coverage20",
        "small_cap_quality_score",
    ]
    top_negative_size[cols].to_csv(OUT_DIR / "top_negative_size_factors.csv", index=False)
    smallcap_positive[cols].head(40).to_csv(OUT_DIR / "smallcap_positive_recent_ic.csv", index=False)
    stable[cols].head(40).to_csv(OUT_DIR / "smallcap_stable_ic.csv", index=False)
    diag_df.to_csv(OUT_DIR / "candidate_top_group_diagnostics.csv", index=False)

    summary = {
        "style_group_summary": style_summary,
        "market_state_extract": {
            "benchmark_returns": feature["market_state"]["returns"]["benchmark"]["return_windows"],
            "benchmark_vol": feature["market_state"]["returns"]["benchmark"]["vol_windows"],
            "turnover": feature["market_state"]["turnover"],
            "fed_model": feature["market_state"]["fed_model"],
            "index_pe_ttm": feature["market_state"]["index_indicators"]["pe_ttm"],
            "index_pb_lf": feature["market_state"]["index_indicators"]["pb_lf"],
            "index_total_market_value": feature["market_state"]["index_indicators"]["total_market_value"],
        },
        "small_cap_style_state": feature["style_state"]["styles"]["small_cap"],
        "top_negative_size_factors": top_negative_size[cols].head(15).to_dict(orient="records"),
        "smallcap_positive_recent_ic": smallcap_positive[cols].head(15).to_dict(orient="records"),
        "smallcap_stable_ic": stable[cols].head(15).to_dict(orient="records"),
        "candidate_top_group_diagnostics": diag_df.to_dict(orient="records"),
    }
    (OUT_DIR / "small_cap_research_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
