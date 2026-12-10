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

from quant_core.data.adapter import MatrixAdapter


ROOT = Path(__file__).resolve().parents[12]
ASOF = pd.Timestamp("2025-04-29")
START = "2024-04-29"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-04-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-04-30.json"
OUT = Path(__file__).with_name("large_cap_analysis_summary.json")


def safe_float(x):
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except TypeError:
        pass
    return float(x)


def rank_corr(a: pd.Series, b: pd.Series) -> float | None:
    df = pd.concat([a, b], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    if len(df) < 30:
        return None
    return safe_float(df.iloc[:, 0].rank().corr(df.iloc[:, 1].rank()))


def zscore(s: pd.Series) -> pd.Series:
    s = s.replace([np.inf, -np.inf], np.nan)
    sd = s.std()
    if not np.isfinite(sd) or sd == 0:
        return s * np.nan
    return (s - s.mean()) / sd


def latest_row(df: pd.DataFrame, asof: pd.Timestamp = ASOF) -> pd.Series:
    part = df.loc[df.index <= asof]
    if part.empty:
        return pd.Series(dtype=float)
    return part.iloc[-1]


def window_ic(summary: dict, window: str, field: str) -> float | None:
    try:
        return safe_float(summary["analysis"]["ic_series"]["windows"][window][field])
    except KeyError:
        return None


def window_dd(summary: dict, window: str, field: str) -> float | None:
    try:
        return safe_float(summary["analysis"]["drawdown"]["windows"][window][field])
    except KeyError:
        return None


def summarize_factor_pack(feature_pack: dict, current_refs: dict[str, pd.Series], resource_paths: dict[str, Path]) -> pd.DataFrame:
    rows: list[dict] = []
    for code, fs in feature_pack["factor_summaries"].items():
        expo = fs.get("style_exposure") or {}
        row = {
            "factor": code,
            "category": fs.get("category"),
            "display_name": fs.get("display_name"),
            "status": fs.get("status"),
            "score_path": fs.get("score_path"),
            "latest_non_null": fs.get("latest_non_null"),
            "coverage_20": (fs.get("windows") or {}).get("20", {}).get("coverage"),
            "coverage_60": (fs.get("windows") or {}).get("60", {}).get("coverage"),
            "coverage_120": (fs.get("windows") or {}).get("120", {}).get("coverage"),
            "size_exposure": safe_float(expo.get("size")),
            "beta_exposure": safe_float(expo.get("beta")),
            "growth_exposure": safe_float(expo.get("growth")),
            "value_btop_exposure": safe_float(expo.get("value_btop")),
            "earnings_yield_exposure": safe_float(expo.get("earnings_yield")),
            "ic20_mean": window_ic(fs, "20", "mean"),
            "ic60_mean": window_ic(fs, "60", "mean"),
            "ic120_mean": window_ic(fs, "120", "mean"),
            "ir20": window_ic(fs, "20", "ir"),
            "ir60": window_ic(fs, "60", "ir"),
            "ir120": window_ic(fs, "120", "ir"),
            "dd20": window_dd(fs, "20", "group_top_relative_drawdown"),
            "dd60": window_dd(fs, "60", "group_top_relative_drawdown"),
            "dd120": window_dd(fs, "120", "group_top_relative_drawdown"),
        }
        score_path = resource_paths.get(code) or (ROOT / fs["score_path"] if fs.get("score_path") else None)
        if score_path and score_path.exists():
            try:
                score = pd.read_parquet(score_path)
                score.index = pd.to_datetime(score.index)
                s = latest_row(score)
                row["current_size_rank_corr"] = rank_corr(s, current_refs["size"])
                row["current_weight_rank_corr"] = rank_corr(s, current_refs["weight"])
                row["current_turnover_rank_corr"] = rank_corr(s, current_refs["turnover"])
                row["current_beta_rank_corr"] = rank_corr(s, current_refs["beta"])
                row["current_btop_rank_corr"] = rank_corr(s, current_refs["btop"])
                row["current_growth_rank_corr"] = rank_corr(s, current_refs["growth"])
            except Exception as exc:  # noqa: BLE001
                row["score_read_error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    df = pd.DataFrame(rows)
    for c in [
        "size_exposure",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ir20",
        "ir60",
        "ir120",
        "coverage_20",
        "coverage_60",
        "coverage_120",
        "current_size_rank_corr",
        "current_weight_rank_corr",
        "current_turnover_rank_corr",
    ]:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df["large_cap_score"] = (
        1.8 * df["current_size_rank_corr"].fillna(df["size_exposure"]).fillna(0)
        + 0.7 * df["ic60_mean"].fillna(0)
        + 0.5 * df["ic20_mean"].fillna(0)
        + 0.25 * df["ir60"].fillna(0)
        + 0.10 * df["ir20"].fillna(0)
        + 0.25 * df["coverage_20"].fillna(0)
        - 0.25 * df["current_weight_rank_corr"].fillna(0).abs()
        - 0.15 * df["current_turnover_rank_corr"].fillna(0).abs()
    )
    return df


def compute_style_performance(adapter: MatrixAdapter) -> dict:
    close = adapter.load_panel("ricequant_cn_eq_stock_quote_1d_close", start=START, end=str(ASOF.date()))
    size = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_size", start=START, end=str(ASOF.date()))
    universe = adapter.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=START,
        end=str(ASOF.date()),
    )
    turnover = adapter.load_panel("ricequant_cn_eq_stock_turnover_1d_month", start=START, end=str(ASOF.date()))
    beta = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_beta", start=START, end=str(ASOF.date()))
    btop = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_btop", start=START, end=str(ASOF.date()))
    growth = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_growth", start=START, end=str(ASOF.date()))

    common_dates = close.index.intersection(size.index).intersection(universe.index)
    close = close.reindex(common_dates)
    size = size.reindex(common_dates)
    universe = universe.reindex(common_dates)
    turnover = turnover.reindex(common_dates)
    beta = beta.reindex(common_dates)
    btop = btop.reindex(common_dates)
    growth = growth.reindex(common_dates)

    returns = close.pct_change()
    rows = []
    for i in range(1, len(common_dates)):
        d = common_dates[i]
        prev = common_dates[i - 1]
        mask = universe.loc[prev].eq(1) & size.loc[prev].notna() & returns.loc[d].notna()
        if mask.sum() < 100:
            continue
        exposure = size.loc[prev, mask]
        ret = returns.loc[d, mask]
        q20, q80 = exposure.quantile([0.2, 0.8])
        large = exposure >= q80
        small = exposure <= q20
        if large.sum() < 20 or small.sum() < 20:
            continue
        rows.append(
            {
                "date": d,
                "large_ret": ret[large].mean(),
                "small_ret": ret[small].mean(),
                "spread": ret[large].mean() - ret[small].mean(),
                "large_beta": beta.loc[prev, ret[large].index].mean(),
                "small_beta": beta.loc[prev, ret[small].index].mean(),
                "large_turnover": turnover.loc[prev, ret[large].index].median(),
                "small_turnover": turnover.loc[prev, ret[small].index].median(),
                "large_btop": btop.loc[prev, ret[large].index].mean(),
                "small_btop": btop.loc[prev, ret[small].index].mean(),
                "large_growth": growth.loc[prev, ret[large].index].mean(),
                "small_growth": growth.loc[prev, ret[small].index].mean(),
                "n_large": int(large.sum()),
                "n_small": int(small.sum()),
            }
        )
    daily = pd.DataFrame(rows).set_index("date")
    out: dict[str, dict] = {}
    for w in [20, 60, 120, 240]:
        part = daily.tail(w)
        if part.empty:
            continue
        spread = part["spread"]
        out[str(w)] = {
            "rows": int(len(part)),
            "large_return": safe_float((1 + part["large_ret"]).prod() - 1),
            "small_return": safe_float((1 + part["small_ret"]).prod() - 1),
            "large_minus_small_return": safe_float((1 + spread).prod() - 1),
            "spread_mean_daily": safe_float(spread.mean()),
            "spread_ann_vol": safe_float(spread.std() * np.sqrt(252)),
            "spread_hit_rate": safe_float((spread > 0).mean()),
            "large_beta_mean": safe_float(part["large_beta"].mean()),
            "small_beta_mean": safe_float(part["small_beta"].mean()),
            "large_turnover_median": safe_float(part["large_turnover"].median()),
            "small_turnover_median": safe_float(part["small_turnover"].median()),
            "large_btop_mean": safe_float(part["large_btop"].mean()),
            "small_btop_mean": safe_float(part["small_btop"].mean()),
            "large_growth_mean": safe_float(part["large_growth"].mean()),
            "small_growth_mean": safe_float(part["small_growth"].mean()),
        }
    current_universe = universe.loc[universe.index <= ASOF].iloc[-1].eq(1)
    current_refs = {
        "size": size.loc[size.index <= ASOF].iloc[-1].where(current_universe),
        "turnover": turnover.loc[turnover.index <= ASOF].iloc[-1].where(current_universe),
        "beta": beta.loc[beta.index <= ASOF].iloc[-1].where(current_universe),
        "btop": btop.loc[btop.index <= ASOF].iloc[-1].where(current_universe),
        "growth": growth.loc[growth.index <= ASOF].iloc[-1].where(current_universe),
    }
    return {"window_stats": out, "current_refs": current_refs}


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    resources = manifest["resources"]
    resource_paths = {
        r["name"]: ROOT / r["path"]
        for r in resources
        if r.get("source_type") == "factor_cache" and r.get("path")
    }
    matrix_md = [
        r["metadata_md"]
        for r in resources
        if r.get("source_type") == "matrix" and r.get("metadata_md")
    ]
    adapter = MatrixAdapter(ROOT / ".data/matrix", auto_update=False)
    style_perf = compute_style_performance(adapter)
    weight = adapter.state_at("gild_cn_eq_stock_index_weight_1d_index_000906_xshg_weight", ASOF)
    current_refs = dict(style_perf["current_refs"])
    current_refs["weight"] = weight
    factors = summarize_factor_pack(feature_pack, current_refs, resource_paths)

    eligible = factors[
        (factors["status"] == "ok")
        & (factors["coverage_20"] >= 0.90)
        & (factors["ic60_mean"] > 0)
        & (factors["current_size_rank_corr"].fillna(factors["size_exposure"]) > 0.05)
    ].copy()
    top_large_cap = eligible.sort_values("large_cap_score", ascending=False).head(20)

    pure_size = factors[factors["category"].eq("size")].sort_values("large_cap_score", ascending=False)
    high_weight_proxy = factors[
        factors["current_weight_rank_corr"].abs().fillna(0) > 0.55
    ].sort_values("current_weight_rank_corr", ascending=False)
    negative_recent = factors[
        (factors["current_size_rank_corr"].fillna(factors["size_exposure"]) > 0.05)
        & (factors["ic20_mean"] < 0)
    ].sort_values("ic20_mean")

    output = {
        "asof_date": str(ASOF.date()),
        "feature_pack_path": str(FEATURE_PACK.relative_to(ROOT)),
        "resource_manifest_path": str(RESOURCE_MANIFEST.relative_to(ROOT)),
        "matrix_metadata_used": matrix_md,
        "style_performance": style_perf["window_stats"],
        "style_state_large_cap": feature_pack["style_state"]["styles"]["large_cap"],
        "market_state": feature_pack["market_state"],
        "top_large_cap_candidates": top_large_cap[
            [
                "factor",
                "category",
                "display_name",
                "large_cap_score",
                "current_size_rank_corr",
                "current_weight_rank_corr",
                "current_turnover_rank_corr",
                "size_exposure",
                "beta_exposure",
                "growth_exposure",
                "value_btop_exposure",
                "earnings_yield_exposure",
                "ic20_mean",
                "ic60_mean",
                "ic120_mean",
                "ir20",
                "ir60",
                "ir120",
                "coverage_20",
                "dd20",
                "dd60",
            ]
        ].replace({np.nan: None}).to_dict(orient="records"),
        "pure_size_factor_diagnostics": pure_size[
            [
                "factor",
                "display_name",
                "large_cap_score",
                "current_size_rank_corr",
                "current_weight_rank_corr",
                "current_turnover_rank_corr",
                "ic20_mean",
                "ic60_mean",
                "ic120_mean",
                "ir20",
                "ir60",
                "coverage_20",
                "dd20",
                "dd60",
            ]
        ].replace({np.nan: None}).to_dict(orient="records"),
        "possible_index_weight_proxies": high_weight_proxy[
            [
                "factor",
                "category",
                "display_name",
                "current_weight_rank_corr",
                "current_size_rank_corr",
                "ic20_mean",
                "ic60_mean",
            ]
        ].replace({np.nan: None}).head(20).to_dict(orient="records"),
        "large_cap_positive_but_recent_negative": negative_recent[
            [
                "factor",
                "category",
                "display_name",
                "current_size_rank_corr",
                "size_exposure",
                "ic20_mean",
                "ic60_mean",
                "coverage_20",
            ]
        ].replace({np.nan: None}).head(20).to_dict(orient="records"),
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
