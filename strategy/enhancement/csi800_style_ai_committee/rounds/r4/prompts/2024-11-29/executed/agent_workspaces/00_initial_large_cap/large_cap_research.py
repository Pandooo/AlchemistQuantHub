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


ROOT = Path(__file__).resolve()
while ROOT.name != "AlchemistQuantHub":
    ROOT = ROOT.parent

ASOF = pd.Timestamp("2024-11-28")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-11-29.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-11-29.json"
OUT_DIR = Path(__file__).resolve().parent


def _read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _matrix(path: str) -> pd.DataFrame:
    df = pd.read_parquet(ROOT / path)
    if isinstance(df.index, pd.MultiIndex):
        names = list(df.index.names)
        level = names.index("biz_date") if "biz_date" in names else len(names) - 1
        idx = pd.to_datetime(df.index.get_level_values(level))
        df = df.copy()
        df.index = idx
        df = df.groupby(level=0).last()
    else:
        df = df.copy()
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    return df.loc[df.index <= ASOF]


def _asof_row(df: pd.DataFrame) -> pd.Series:
    return df.loc[:ASOF].iloc[-1]


def _window_returns(close: pd.DataFrame, symbols: list[str], window: int) -> pd.Series:
    hist = close.loc[:ASOF, symbols].tail(window + 1)
    if len(hist) < window + 1:
        return pd.Series(dtype="float64")
    start = hist.iloc[0].replace(0, np.nan)
    end = hist.iloc[-1]
    return end / start - 1.0


def _daily_group_stats(close: pd.DataFrame, symbols: list[str], window: int) -> dict:
    hist = close.loc[:ASOF, symbols].tail(window + 1)
    if len(hist) < 2:
        return {"vol_ann": None, "max_drawdown": None}
    daily = hist.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    ew = daily.mean(axis=1, skipna=True).dropna()
    if ew.empty:
        return {"vol_ann": None, "max_drawdown": None}
    nav = (1.0 + ew).cumprod()
    dd = nav / nav.cummax() - 1.0
    return {
        "vol_ann": float(ew.std(ddof=0) * np.sqrt(252)),
        "max_drawdown": float(dd.min()),
    }


def _ic(summary: dict, window: str, field: str, default=None):
    return (
        summary.get("analysis", {})
        .get("ic_series", {})
        .get("windows", {})
        .get(window, {})
        .get(field, default)
    )


def _dd(summary: dict, window: str, field: str, default=None):
    return (
        summary.get("analysis", {})
        .get("drawdown", {})
        .get("windows", {})
        .get(window, {})
        .get(field, default)
    )


def build_style_diagnostics() -> dict:
    size = _matrix(".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.parquet")
    close = _matrix(".data/matrix/ricequant_cn_eq_stock_quote_1d_close.parquet")
    universe = _matrix(".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.parquet")
    turnover = _matrix(".data/matrix/ricequant_cn_eq_stock_turnover_1d_month.parquet")
    industry = _matrix(".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.parquet")

    member = _asof_row(universe)
    size_row = _asof_row(size)
    eligible = sorted(set(member.index[member > 0]) & set(size_row.dropna().index) & set(close.columns))
    size_cs = size_row[eligible].dropna().sort_values()
    n = len(size_cs)
    small = size_cs.index[: max(1, n // 5)].tolist()
    large = size_cs.index[-max(1, n // 5) :].tolist()
    universe_symbols = size_cs.index.tolist()

    returns = {}
    for window in (20, 60, 120, 252):
        large_r = _window_returns(close, large, window)
        small_r = _window_returns(close, small, window)
        uni_r = _window_returns(close, universe_symbols, window)
        returns[str(window)] = {
            "large_equal_return": float(large_r.mean()) if not large_r.empty else None,
            "small_equal_return": float(small_r.mean()) if not small_r.empty else None,
            "universe_equal_return": float(uni_r.mean()) if not uni_r.empty else None,
            "large_minus_small": float(large_r.mean() - small_r.mean()) if not large_r.empty and not small_r.empty else None,
            "large_minus_universe": float(large_r.mean() - uni_r.mean()) if not large_r.empty and not uni_r.empty else None,
            "large_stats": _daily_group_stats(close, large, window),
            "small_stats": _daily_group_stats(close, small, window),
        }

    turnover_row = _asof_row(turnover)
    turnover_stats = {}
    for label, symbols in {"large_top20": large, "small_bottom20": small, "universe": universe_symbols}.items():
        vals = turnover_row.reindex(symbols).dropna()
        turnover_stats[label] = {
            "count": int(vals.shape[0]),
            "mean": float(vals.mean()) if not vals.empty else None,
            "median": float(vals.median()) if not vals.empty else None,
            "p90": float(vals.quantile(0.9)) if not vals.empty else None,
        }

    industry_row = _asof_row(industry)
    large_ind = industry_row.reindex(large).dropna().astype(str)
    counts = large_ind.value_counts()
    industry_concentration = {
        "large_top5_industries": [
            {"industry": str(k), "count": int(v), "weight": float(v / len(large))}
            for k, v in counts.head(5).items()
        ],
        "large_hhi": float(((counts / len(large)) ** 2).sum()) if len(large) else None,
        "industry_non_null": int(large_ind.shape[0]),
        "large_bucket_size": len(large),
        "small_bucket_size": len(small),
        "universe_size_with_size_exposure": n,
    }

    return {
        "asof": ASOF.strftime("%Y-%m-%d"),
        "cne5_size_bucket_returns": returns,
        "turnover_by_cne5_size_bucket": turnover_stats,
        "industry_concentration": industry_concentration,
    }


def build_factor_rankings(feature_pack: dict) -> tuple[list[dict], list[dict], list[dict]]:
    rows = []
    for code, summary in feature_pack["factor_summaries"].items():
        exposure = summary.get("style_exposure", {})
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "last_observed_date": summary.get("last_observed_date"),
                "status": summary.get("status"),
                "coverage_20": summary.get("windows", {}).get("20", {}).get("coverage"),
                "size_exposure": exposure.get("size"),
                "beta_exposure": exposure.get("beta"),
                "growth_exposure": exposure.get("growth"),
                "value_btop_exposure": exposure.get("value_btop"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "ic20_mean": _ic(summary, "20", "mean"),
                "ic60_mean": _ic(summary, "60", "mean"),
                "ic120_mean": _ic(summary, "120", "mean"),
                "ic20_ir": _ic(summary, "20", "ir"),
                "ic60_ir": _ic(summary, "60", "ir"),
                "ic120_ir": _ic(summary, "120", "ir"),
                "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
                "top_rel_dd_20": _dd(summary, "20", "group_top_relative_drawdown"),
                "top_rel_dd_60": _dd(summary, "60", "group_top_relative_drawdown"),
                "top_rel_dd_120": _dd(summary, "120", "group_top_relative_drawdown"),
                "source_path": summary.get("source_path"),
                "score_path": summary.get("score_path"),
            }
        )
    df = pd.DataFrame(rows)
    df.to_csv(OUT_DIR / "factor_large_cap_screen.csv", index=False)

    active = df[(df["status"] == "ok") & (df["coverage_20"].fillna(0) >= 0.95)].copy()
    active["large_fit_positive_weight"] = active["size_exposure"].fillna(0)
    active["large_fit_inverted_weight"] = -active["size_exposure"].fillna(0)
    active["quality_overlay_score"] = (
        active["size_exposure"].fillna(0)
        + 0.4 * active["ic60_ir"].fillna(0).clip(-2, 2)
        + 0.2 * active["ic120_ir"].fillna(0).clip(-2, 2)
        - 0.2 * active["top_rel_dd_60"].fillna(0).abs().clip(0, 1)
    )

    positive_large = (
        active.sort_values(["large_fit_positive_weight", "ic60_ir"], ascending=[False, False])
        .head(20)
        .replace({np.nan: None})
        .to_dict("records")
    )
    inverted_large = (
        active.sort_values(["large_fit_inverted_weight", "ic60_ir"], ascending=[False, False])
        .head(20)
        .replace({np.nan: None})
        .to_dict("records")
    )
    quality_overlay = (
        active.sort_values("quality_overlay_score", ascending=False)
        .head(25)
        .replace({np.nan: None})
        .to_dict("records")
    )
    return positive_large, inverted_large, quality_overlay


def main() -> None:
    feature_pack = _read_json(FEATURE_PACK)
    manifest = _read_json(RESOURCE_MANIFEST)
    style_diag = build_style_diagnostics()
    positive_large, inverted_large, quality_overlay = build_factor_rankings(feature_pack)

    summary = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "market_state": feature_pack["market_state"],
        "large_cap_style_state": feature_pack["style_state"]["styles"]["large_cap"],
        "style_diagnostics": style_diag,
        "factor_rankings": {
            "positive_size_exposure_top20": positive_large,
            "negative_size_exposure_inverted_top20": inverted_large,
            "quality_overlay_top25": quality_overlay,
        },
    }
    with (OUT_DIR / "large_cap_research_summary.json").open("w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
