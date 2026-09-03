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
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-07-31.json"
WORKSPACE = Path(__file__).resolve().parent
ASOF = "2024-07-30"


def _window_stat(series: pd.Series, n: int) -> dict[str, float | int | None]:
    s = series.dropna().tail(n)
    if s.empty:
        return {"rows": 0, "sum": None, "ann_return": None, "ann_vol": None, "max_drawdown": None}
    nav = (1.0 + s).cumprod()
    dd = nav / nav.cummax() - 1.0
    return {
        "rows": int(len(s)),
        "sum": float(nav.iloc[-1] - 1.0),
        "ann_return": float(nav.iloc[-1] ** (252 / len(s)) - 1.0),
        "ann_vol": float(s.std(ddof=0) * np.sqrt(252)),
        "max_drawdown": float(dd.min()),
    }


def build_style_spread() -> dict:
    adapter = MatrixAdapter(auto_update=False)
    start = "2023-07-01"
    close = adapter.load_panel(
        "ricequant_cn_eq_stock_quote_1d_close",
        start=start,
        end=ASOF,
    )
    growth = adapter.load_panel(
        "mkt_cn_eq_stock_barra_cne5_1d_growth",
        start=start,
        end=ASOF,
        calendar=close.index,
    )
    size = adapter.load_panel(
        "mkt_cn_eq_stock_barra_cne5_1d_size",
        start=start,
        end=ASOF,
        calendar=close.index,
    )
    universe = adapter.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=ASOF,
        calendar=close.index,
    )
    returns = close.pct_change()

    rows = []
    for i in range(1, len(close.index)):
        date = close.index[i]
        prev = close.index[i - 1]
        member = universe.loc[prev].fillna(0) > 0
        expo = growth.loc[prev].where(member).dropna()
        r = returns.loc[date].reindex(expo.index).replace([np.inf, -np.inf], np.nan).dropna()
        expo = expo.reindex(r.index).dropna()
        if len(expo) < 200:
            continue
        q_hi = expo.quantile(0.8)
        q_lo = expo.quantile(0.2)
        hi = expo[expo >= q_hi].index
        lo = expo[expo <= q_lo].index
        if len(hi) < 20 or len(lo) < 20:
            continue
        hi_ret = r.reindex(hi).mean()
        lo_ret = r.reindex(lo).mean()
        uni_ret = r.mean()
        rows.append(
            {
                "date": date,
                "growth_top": hi_ret,
                "growth_bottom": lo_ret,
                "growth_spread_top_minus_bottom": hi_ret - lo_ret,
                "growth_top_minus_universe": hi_ret - uni_ret,
                "universe_equal": uni_ret,
                "top_size_exposure": float(size.loc[prev].reindex(hi).mean()),
                "bottom_size_exposure": float(size.loc[prev].reindex(lo).mean()),
            }
        )
    spread = pd.DataFrame(rows).set_index("date")
    spread.to_csv(WORKSPACE / "growth_style_daily_spread.csv", index=True)
    return {
        "window_stats": {
            str(n): {
                "growth_spread_top_minus_bottom": _window_stat(spread["growth_spread_top_minus_bottom"], n),
                "growth_top_minus_universe": _window_stat(spread["growth_top_minus_universe"], n),
                "universe_equal": _window_stat(spread["universe_equal"], n),
            }
            for n in (20, 60, 120, 252)
        },
        "latest_size_exposure_gap_top_minus_bottom": float(
            spread["top_size_exposure"].dropna().iloc[-1] - spread["bottom_size_exposure"].dropna().iloc[-1]
        ),
        "last_observed_date": str(spread.index.max().date()) if not spread.empty else None,
        "rows": int(len(spread)),
    }


def _metric(obj: dict, path: tuple[str, ...], default=np.nan):
    cur = obj
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def build_factor_screen(feature_pack: dict) -> dict:
    rows = []
    for code, obj in feature_pack["factor_summaries"].items():
        exposure = obj.get("style_exposure") or {}
        rows.append(
            {
                "factor": code,
                "display_name": obj.get("display_name"),
                "category": obj.get("category"),
                "latest_non_null": obj.get("latest_non_null"),
                "n_symbols": obj.get("n_symbols"),
                "growth_exposure": exposure.get("growth"),
                "size_exposure": exposure.get("size"),
                "value_btop_exposure": exposure.get("value_btop"),
                "earnings_yield_exposure": exposure.get("earnings_yield"),
                "beta_exposure": exposure.get("beta"),
                "ic_latest": _metric(obj, ("analysis", "ic_series", "latest")),
                "ic20_mean": _metric(obj, ("analysis", "ic_series", "windows", "20", "mean")),
                "ic60_mean": _metric(obj, ("analysis", "ic_series", "windows", "60", "mean")),
                "ic120_mean": _metric(obj, ("analysis", "ic_series", "windows", "120", "mean")),
                "ir20": _metric(obj, ("analysis", "ic_series", "windows", "20", "ir")),
                "ir60": _metric(obj, ("analysis", "ic_series", "windows", "60", "ir")),
                "ir120": _metric(obj, ("analysis", "ic_series", "windows", "120", "ir")),
                "top_dd20": _metric(obj, ("analysis", "drawdown", "windows", "20", "group_top_relative_drawdown")),
                "top_dd60": _metric(obj, ("analysis", "drawdown", "windows", "60", "group_top_relative_drawdown")),
                "top_dd120": _metric(obj, ("analysis", "drawdown", "windows", "120", "group_top_relative_drawdown")),
            }
        )
    df = pd.DataFrame(rows)
    for col in [
        "growth_exposure",
        "size_exposure",
        "value_btop_exposure",
        "earnings_yield_exposure",
        "beta_exposure",
        "ic_latest",
        "ic20_mean",
        "ic60_mean",
        "ic120_mean",
        "ir20",
        "ir60",
        "ir120",
        "top_dd20",
        "top_dd60",
        "top_dd120",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["is_growth_label"] = df["category"].eq("growth")
    df["is_growth_or_revision"] = df["category"].isin(["growth", "sentiment"])
    df["ic_stability_score"] = (
        df[["ic20_mean", "ic60_mean", "ic120_mean"]].mean(axis=1)
        + 0.03 * df[["ir20", "ir60", "ir120"]].mean(axis=1)
        + 0.02 * df["ic_latest"].fillna(0)
    )
    df["drawdown_penalty"] = df[["top_dd20", "top_dd60", "top_dd120"]].min(axis=1).fillna(0).abs()
    df["growth_fit_score"] = (
        df["is_growth_label"].astype(float) * 0.08
        + df["is_growth_or_revision"].astype(float) * 0.04
        + df["growth_exposure"].fillna(0).clip(-0.5, 0.5) * 0.05
    )
    df["screen_score"] = df["ic_stability_score"] + df["growth_fit_score"] - 0.05 * df["drawdown_penalty"]
    df.sort_values(["is_growth_or_revision", "screen_score"], ascending=[False, False]).to_csv(
        WORKSPACE / "factor_screen_growth.csv", index=False
    )

    growth_pool = df[df["is_growth_or_revision"]].sort_values("screen_score", ascending=False)
    top_growth = growth_pool.head(20).replace({np.nan: None}).to_dict(orient="records")
    rejected = (
        df[
            df["factor"].isin(
                [
                    "CON_FORECAST_NP_3MCHG",
                    "EPS_ACCELERATION",
                    "EPS_TTM_ACCELERATION",
                    "NP_TTM_YOY",
                    "OP_TTM_YOY",
                    "SUE_2ND",
                    "ABCM_V3_LONG",
                    "ABCM_V3_SHORT",
                    "MOMENTUM_1M",
                    "REVERSE_1M",
                ]
            )
        ]
        .sort_values("screen_score", ascending=False)
        .replace({np.nan: None})
        .to_dict(orient="records")
    )
    return {
        "top_growth_or_revision": top_growth,
        "selected_factor_rows": rejected,
        "all_factor_count": int(len(df)),
        "growth_or_revision_count": int(len(growth_pool)),
        "missing_style_exposure_count": int(df["growth_exposure"].isna().sum()),
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    resource_manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    result = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "style_state": feature_pack["style_state"]["styles"]["growth"],
        "style_spread": build_style_spread(),
        "factor_screen": build_factor_screen(feature_pack),
        "resource_counts": {
            "feature_inputs": len(feature_pack.get("inputs", [])),
            "manifest_resources": len(resource_manifest.get("resources", [])),
        },
    }
    (WORKSPACE / "growth_initial_analysis.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(result["style_spread"], ensure_ascii=False, indent=2))
    print(json.dumps(result["factor_screen"]["top_growth_or_revision"][:12], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
