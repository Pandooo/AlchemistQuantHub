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


def _find_project_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    raise RuntimeError("cannot locate project root")


ROOT = _find_project_root()
ASOF = "2024-08-29"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-08-30.json"
OUTPUT = Path(__file__).with_name("small_cap_analysis.json")


def _last_on_or_before(df: pd.DataFrame, date: str) -> pd.Series:
    sub = df.loc[df.index <= date]
    if sub.empty:
        raise ValueError(f"no data on or before {date}")
    return sub.iloc[-1]


def _window_return(close: pd.DataFrame, asof: str, days: int) -> pd.Series:
    sub = close.loc[close.index <= asof].tail(days + 1)
    if len(sub) < 2:
        return pd.Series(dtype=float)
    return sub.iloc[-1] / sub.iloc[0] - 1.0


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        val = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(val) or np.isinf(val):
        return None
    return val


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    factors = fp["factor_summaries"]

    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", auto_update=False)
    member = adapter.get_matrix(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start="2023-08-01",
        end=ASOF,
        warn_stale=False,
    )
    size = adapter.get_matrix(
        "mkt_cn_eq_stock_barra_cne5_1d_size",
        start="2023-08-01",
        end=ASOF,
        warn_stale=False,
    )
    close = adapter.get_matrix(
        "ricequant_cn_eq_stock_quote_1d_close",
        start="2023-08-01",
        end=ASOF,
        warn_stale=False,
    )
    turnover = adapter.get_matrix(
        "ricequant_cn_eq_stock_turnover_1d_month",
        start="2023-08-01",
        end=ASOF,
        warn_stale=False,
    )

    asof_member = _last_on_or_before(member, ASOF).fillna(0) > 0
    symbols = list(asof_member[asof_member].index)
    asof_size = _last_on_or_before(size, ASOF).reindex(symbols).dropna()
    small_symbols = list(asof_size.nsmallest(max(1, int(len(asof_size) * 0.2))).index)
    large_symbols = list(asof_size.nlargest(max(1, int(len(asof_size) * 0.2))).index)

    rel_returns = {}
    for days in (20, 60, 120, 252):
        ret = _window_return(close.reindex(columns=symbols), ASOF, days)
        small_ret = ret.reindex(small_symbols).median(skipna=True)
        large_ret = ret.reindex(large_symbols).median(skipna=True)
        rel_returns[str(days)] = {
            "small_median_return": _safe_float(small_ret),
            "large_median_return": _safe_float(large_ret),
            "small_minus_large": _safe_float(small_ret - large_ret),
            "small_count": int(ret.reindex(small_symbols).notna().sum()),
            "large_count": int(ret.reindex(large_symbols).notna().sum()),
        }

    turnover_asof = _last_on_or_before(turnover, ASOF).reindex(symbols)
    size_turnover = pd.concat(
        {
            "size": asof_size,
            "turnover": turnover_asof.reindex(asof_size.index),
        },
        axis=1,
    ).dropna()
    turnover_state = {
        "small_quintile_median": _safe_float(size_turnover.loc[small_symbols, "turnover"].median()),
        "large_quintile_median": _safe_float(size_turnover.loc[large_symbols, "turnover"].median()),
        "size_turnover_spearman": _safe_float(size_turnover["size"].corr(size_turnover["turnover"], method="spearman")),
    }

    rows = []
    for code, summary in factors.items():
        ic = summary.get("analysis", {}).get("ic_series", {}).get("windows", {})
        dd = summary.get("analysis", {}).get("drawdown", {}).get("windows", {})
        exposure = summary.get("style_exposure", {})
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "coverage_20": summary.get("windows", {}).get("20", {}).get("coverage"),
                "coverage_60": summary.get("windows", {}).get("60", {}).get("coverage"),
                "latest_non_null": summary.get("latest_non_null"),
                "size_exposure": exposure.get("size"),
                "beta_exposure": exposure.get("beta"),
                "growth_exposure": exposure.get("growth"),
                "value_btop_exposure": exposure.get("value_btop"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "ic20_mean": ic.get("20", {}).get("mean"),
                "ic20_ir": ic.get("20", {}).get("ir"),
                "ic60_mean": ic.get("60", {}).get("mean"),
                "ic60_ir": ic.get("60", {}).get("ir"),
                "ic120_mean": ic.get("120", {}).get("mean"),
                "ic120_ir": ic.get("120", {}).get("ir"),
                "dd20_top_rel": dd.get("20", {}).get("group_top_relative_drawdown"),
                "dd60_top_rel": dd.get("60", {}).get("group_top_relative_drawdown"),
                "score_path": summary.get("score_path"),
                "source_path": summary.get("source_path"),
            }
        )

    factor_df = pd.DataFrame(rows)
    for col in [
        "coverage_20",
        "coverage_60",
        "size_exposure",
        "beta_exposure",
        "growth_exposure",
        "value_btop_exposure",
        "earnings_yield_exposure",
        "ic20_mean",
        "ic20_ir",
        "ic60_mean",
        "ic60_ir",
        "ic120_mean",
        "ic120_ir",
        "dd20_top_rel",
        "dd60_top_rel",
    ]:
        factor_df[col] = pd.to_numeric(factor_df[col], errors="coerce")

    liquid = factor_df[(factor_df["coverage_20"] >= 0.7) & (factor_df["latest_non_null"] >= 600)].copy()
    small_like = liquid.sort_values("size_exposure", ascending=True).head(25)
    alpha_small = liquid[
        (liquid["size_exposure"] < 0)
        & (liquid["ic20_mean"] > 0)
        & (liquid["ic60_mean"] > -0.01)
    ].copy()
    alpha_small["selection_score"] = (
        -alpha_small["size_exposure"].clip(upper=0)
        + alpha_small["ic20_mean"].fillna(0) * 2.0
        + alpha_small["ic60_mean"].fillna(0)
        - alpha_small["beta_exposure"].clip(lower=0).fillna(0) * 0.25
        + alpha_small["coverage_20"].fillna(0) * 0.2
    )
    alpha_small = alpha_small.sort_values("selection_score", ascending=False).head(30)

    output = {
        "asof_date": ASOF,
        "universe_count": len(symbols),
        "size_snapshot": {
            "small_quintile_size_max": _safe_float(asof_size.reindex(small_symbols).max()),
            "large_quintile_size_min": _safe_float(asof_size.reindex(large_symbols).min()),
            "size_mean": _safe_float(asof_size.mean()),
            "size_median": _safe_float(asof_size.median()),
        },
        "small_vs_large_returns": rel_returns,
        "turnover_state": turnover_state,
        "top_negative_size_exposure_factors": small_like.to_dict(orient="records"),
        "top_alpha_small_cap_candidates": alpha_small.to_dict(orient="records"),
        "market_state_extract": {
            "benchmark_return_windows": fp["market_state"]["returns"]["benchmark"]["return_windows"],
            "benchmark_vol_windows": fp["market_state"]["returns"]["benchmark"]["vol_windows"],
            "turnover": fp["market_state"]["turnover"],
            "fed_model": fp["market_state"]["fed_model"],
            "index_valuation_percentiles": {
                key: fp["market_state"]["index_indicators"][key]["percentile_5y"]
                for key in ["pe_ttm", "pb_lf", "pb_ttm", "dividend_yield_ttm"]
            },
        },
        "style_state_small_cap": fp["style_state"]["styles"]["small_cap"],
    }
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
