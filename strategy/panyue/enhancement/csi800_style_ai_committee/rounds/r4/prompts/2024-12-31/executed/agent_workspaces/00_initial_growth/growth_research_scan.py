#!/usr/bin/env python3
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
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path.cwd()
ASOF = pd.Timestamp("2024-12-30")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-12-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-12-31.json"
WORKSPACE = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/prompts/2024-12-31/executed/agent_workspaces/00_initial_growth"

GROWTH_MATRIX = ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_growth.parquet"
UNIVERSE_MATRIX = ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet"


def normalize_date_index(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if isinstance(out.index, pd.MultiIndex):
        names = list(out.index.names)
        if "biz_date" in names:
            values = out.index.get_level_values("biz_date")
        elif "date" in names:
            values = out.index.get_level_values("date")
        else:
            values = out.index.get_level_values(-1)
    else:
        values = out.index
    out.index = pd.to_datetime(values)
    out = out.sort_index()
    if out.index.has_duplicates:
        out = out.groupby(level=0).last()
    out.columns = out.columns.map(str)
    return out


def latest_row_at(df: pd.DataFrame, date: pd.Timestamp) -> pd.Series | None:
    eligible = df.loc[df.index <= date]
    if eligible.empty:
        return None
    return eligible.iloc[-1]


def corr_pair(a: pd.Series, b: pd.Series, symbols: pd.Index) -> float | None:
    aligned = pd.concat([a.reindex(symbols), b.reindex(symbols)], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(aligned) < 50:
        return None
    if aligned.iloc[:, 0].std() == 0 or aligned.iloc[:, 1].std() == 0:
        return None
    return float(aligned.iloc[:, 0].corr(aligned.iloc[:, 1]))


def corr_window(score: pd.DataFrame, growth: pd.DataFrame, universe: pd.DataFrame, n: int) -> dict:
    values: list[float] = []
    for dt in score.loc[score.index <= ASOF].index.unique()[-n:]:
        srow = latest_row_at(score, dt)
        grow = latest_row_at(growth, dt)
        urow = latest_row_at(universe, dt)
        if srow is None or grow is None or urow is None:
            continue
        symbols = urow.index[urow.fillna(0).astype(float) > 0]
        val = corr_pair(srow, grow, symbols)
        if val is not None and np.isfinite(val):
            values.append(val)
    if not values:
        return {"rows": 0, "mean": None, "latest": None, "std": None, "positive_ratio": None}
    arr = np.asarray(values, dtype=float)
    return {
        "rows": int(arr.size),
        "mean": float(arr.mean()),
        "latest": float(arr[-1]),
        "std": float(arr.std(ddof=0)),
        "positive_ratio": float((arr > 0).mean()),
    }


def get_nested(obj: dict, path: list[str], default=None):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    rm = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    growth = normalize_date_index(pd.read_parquet(GROWTH_MATRIX))
    universe = normalize_date_index(pd.read_parquet(UNIVERSE_MATRIX))
    asof_universe = latest_row_at(universe, ASOF)
    if asof_universe is None:
        raise RuntimeError("No universe row available at asof")
    asof_symbols = pd.Index(asof_universe.index[asof_universe.fillna(0).astype(float) > 0])

    rows = []
    for code, info in fp["factor_summaries"].items():
        score_path = info.get("score_path")
        score_file = ROOT / score_path if score_path else None
        if score_file is None or not score_file.exists():
            rows.append({"factor": code, "status": "missing_score_path"})
            continue
        try:
            score = normalize_date_index(pd.read_parquet(score_file))
            score = score.loc[score.index <= ASOF]
            if score.empty:
                rows.append({"factor": code, "status": "no_score_before_asof"})
                continue
            latest_date = score.index[-1]
            latest_score = score.iloc[-1]
            latest_growth = latest_row_at(growth, latest_date)
            latest_universe = latest_row_at(universe, latest_date)
            latest_symbols = asof_symbols
            if latest_universe is not None:
                latest_symbols = pd.Index(latest_universe.index[latest_universe.fillna(0).astype(float) > 0])
            latest_growth_corr = corr_pair(latest_score, latest_growth, latest_symbols) if latest_growth is not None else None
            win20 = corr_window(score, growth, universe, 20)
            win60 = corr_window(score, growth, universe, 60)
            win120 = corr_window(score, growth, universe, 120)
            rows.append(
                {
                    "factor": code,
                    "display_name": info.get("display_name"),
                    "category": info.get("category"),
                    "status": info.get("status"),
                    "score_last_date": str(pd.Timestamp(latest_date).date()),
                    "latest_non_null": info.get("latest_non_null"),
                    "latest_coverage": float(latest_score.reindex(asof_symbols).notna().mean()),
                    "fp_growth_exposure": get_nested(info, ["style_exposure", "growth"]),
                    "fp_size_exposure": get_nested(info, ["style_exposure", "size"]),
                    "fp_earnings_yield_exposure": get_nested(info, ["style_exposure", "earnings_yield"]),
                    "growth_corr_latest_calc": latest_growth_corr,
                    "growth_corr_20_mean": win20["mean"],
                    "growth_corr_20_latest": win20["latest"],
                    "growth_corr_20_positive_ratio": win20["positive_ratio"],
                    "growth_corr_60_mean": win60["mean"],
                    "growth_corr_60_latest": win60["latest"],
                    "growth_corr_60_positive_ratio": win60["positive_ratio"],
                    "growth_corr_120_mean": win120["mean"],
                    "growth_corr_120_latest": win120["latest"],
                    "growth_corr_120_positive_ratio": win120["positive_ratio"],
                    "ic20_mean": get_nested(info, ["analysis", "ic_series", "windows", "20", "mean"]),
                    "ic60_mean": get_nested(info, ["analysis", "ic_series", "windows", "60", "mean"]),
                    "ic120_mean": get_nested(info, ["analysis", "ic_series", "windows", "120", "mean"]),
                    "ir20": get_nested(info, ["analysis", "ic_series", "windows", "20", "ir"]),
                    "ir60": get_nested(info, ["analysis", "ic_series", "windows", "60", "ir"]),
                    "ir120": get_nested(info, ["analysis", "ic_series", "windows", "120", "ir"]),
                    "latest_ic": get_nested(info, ["analysis", "ic_series", "latest"]),
                    "drawdown60_top_rel": get_nested(info, ["analysis", "drawdown", "windows", "60", "group_top_relative_drawdown"]),
                }
            )
        except Exception as exc:  # keep scan complete; individual bad factor becomes a data gap.
            rows.append({"factor": code, "status": "error", "error": repr(exc)})

    df = pd.DataFrame(rows)
    numeric_cols = [
        "fp_growth_exposure",
        "growth_corr_60_mean",
        "growth_corr_20_mean",
        "ic60_mean",
        "ic20_mean",
        "ir60",
        "ir20",
        "latest_coverage",
    ]
    for col in numeric_cols:
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    eligible = df[
        (df["status"].eq("ok"))
        & (df["latest_coverage"] >= 0.7)
        & (df["score_last_date"].ge("2024-11-29"))
    ].copy()
    eligible["growth_value_score"] = (
        eligible["growth_corr_60_mean"].fillna(eligible["fp_growth_exposure"]).fillna(0) * 0.42
        + eligible["growth_corr_20_mean"].fillna(eligible["fp_growth_exposure"]).fillna(0) * 0.18
        + eligible["ic60_mean"].fillna(0) * 0.22
        + eligible["ic20_mean"].fillna(0) * 0.13
        + eligible["ir60"].fillna(0).clip(-2, 2) * 0.05
    )
    growth_category = eligible[eligible["category"].eq("growth")].sort_values("growth_value_score", ascending=False)
    all_growth_expressive = eligible.sort_values("growth_value_score", ascending=False)

    category_summary = (
        eligible.groupby("category", dropna=False)
        .agg(
            count=("factor", "count"),
            median_growth_corr_60=("growth_corr_60_mean", "median"),
            median_ic60=("ic60_mean", "median"),
            median_ir60=("ir60", "median"),
            median_coverage=("latest_coverage", "median"),
        )
        .sort_values(["median_growth_corr_60", "median_ic60"], ascending=False)
        .reset_index()
    )

    summary = {
        "asof_date": str(ASOF.date()),
        "universe_symbols_at_asof": int(len(asof_symbols)),
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "resource_manifest_hash": rm.get("resource_manifest_hash"),
        "growth_style_state": fp["style_state"]["styles"]["growth"],
        "market_state": fp["market_state"],
        "eligible_factor_count": int(len(eligible)),
        "category_summary": category_summary.to_dict(orient="records"),
        "top_growth_category": growth_category.head(20).to_dict(orient="records"),
        "top_all_growth_expressive": all_growth_expressive.head(30).to_dict(orient="records"),
        "stale_or_low_coverage_growth_factors": df[
            (df["category"].eq("growth"))
            & ((pd.to_numeric(df.get("latest_coverage"), errors="coerce") < 0.7) | (df.get("score_last_date", "") < "2024-12-30"))
        ][["factor", "display_name", "score_last_date", "latest_coverage", "status"]].to_dict(orient="records"),
        "scan_errors": df[df["status"].eq("error")][["factor", "error"]].to_dict(orient="records"),
    }

    WORKSPACE.mkdir(parents=True, exist_ok=True)
    df.sort_values(["category", "growth_corr_60_mean", "ic60_mean"], ascending=[True, False, False]).to_csv(
        WORKSPACE / "factor_growth_screen.csv", index=False
    )
    (WORKSPACE / "growth_research_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
