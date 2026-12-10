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


ROOT = next(p for p in Path(__file__).resolve().parents if (p / "README.md").exists() and (p / "quant_core").exists())
ASOF = "2025-02-27"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-02-28.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-02-28.json"
OUT = Path(__file__).with_name("small_cap_analysis.json")


def last_row(df: pd.DataFrame, asof: str = ASOF) -> pd.Series:
    idx = pd.DatetimeIndex(pd.to_datetime(df.index))
    df = df.copy()
    df.index = idx
    df = df.loc[df.index <= pd.Timestamp(asof)]
    if df.empty:
        raise ValueError("no rows at or before asof")
    return df.iloc[-1]


def window_return(close: pd.DataFrame, cols: list[str], n: int) -> tuple[float, float, int]:
    px = close[cols].dropna(axis=1, how="all")
    if len(px) <= n:
        return np.nan, np.nan, int(px.shape[1])
    ret = px.iloc[-1] / px.iloc[-n - 1] - 1.0
    daily = px.pct_change(fill_method=None).iloc[-n:]
    ew_daily = daily.mean(axis=1, skipna=True)
    return float(ret.mean(skipna=True)), float(ew_daily.std(skipna=True) * np.sqrt(252)), int(ret.notna().sum())


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    rm = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))
    resources = {r.get("role") or r.get("name"): r for r in rm["resources"] if r["source_type"] == "matrix"}

    adapter = MatrixAdapter(ROOT / ".data/matrix", auto_update=False)
    universe_name = resources["universe"]["name"]
    size_name = resources["size"]["name"]
    close_name = resources["stock_close"]["name"]
    turnover_name = resources["turnover_month"]["name"]

    universe = adapter.get_matrix(universe_name, T=ASOF, end=ASOF, warn_stale=False)
    members = last_row(universe).fillna(0)
    members = members[members > 0].index.astype(str).tolist()

    size = adapter.get_matrix(size_name, T=ASOF, start="2024-01-01", end=ASOF, columns=members, warn_stale=False)
    size_now = last_row(size).dropna()
    member_cols = [c for c in members if c in size_now.index]
    q20 = size_now.loc[member_cols].quantile(0.2)
    q80 = size_now.loc[member_cols].quantile(0.8)
    small = size_now[size_now <= q20].index.astype(str).tolist()
    large = size_now[size_now >= q80].index.astype(str).tolist()

    close = adapter.get_matrix(close_name, T=ASOF, start="2024-01-01", end=ASOF, columns=member_cols, warn_stale=False)
    close.index = pd.DatetimeIndex(pd.to_datetime(close.index))
    close = close.loc[close.index <= pd.Timestamp(ASOF)].sort_index()

    turnover = adapter.get_matrix(turnover_name, T=ASOF, start="2024-01-01", end=ASOF, columns=member_cols, warn_stale=False)
    turnover.index = pd.DatetimeIndex(pd.to_datetime(turnover.index))
    turnover = turnover.loc[turnover.index <= pd.Timestamp(ASOF)].sort_index()
    turnover_now = last_row(turnover)

    windows = {}
    for n in [20, 60, 120, 252]:
        small_ret, small_vol, small_n = window_return(close, small, n)
        large_ret, large_vol, large_n = window_return(close, large, n)
        all_ret, all_vol, all_n = window_return(close, member_cols, n)
        windows[str(n)] = {
            "small_equal_return": small_ret,
            "large_equal_return": large_ret,
            "all_equal_return": all_ret,
            "small_minus_large_return": small_ret - large_ret,
            "small_daily_vol_annualized": small_vol,
            "large_daily_vol_annualized": large_vol,
            "small_count": small_n,
            "large_count": large_n,
            "all_count": all_n,
        }

    turnover_stats = {
        "small_median_latest": float(turnover_now.reindex(small).median(skipna=True)),
        "large_median_latest": float(turnover_now.reindex(large).median(skipna=True)),
        "all_median_latest": float(turnover_now.reindex(member_cols).median(skipna=True)),
        "small_mean_latest": float(turnover_now.reindex(small).mean(skipna=True)),
        "large_mean_latest": float(turnover_now.reindex(large).mean(skipna=True)),
        "small_to_large_median_ratio": float(
            turnover_now.reindex(small).median(skipna=True)
            / turnover_now.reindex(large).median(skipna=True)
        ),
        "small_last20_median_mean": float(turnover[small].median(axis=1, skipna=True).tail(20).mean()),
        "large_last20_median_mean": float(turnover[large].median(axis=1, skipna=True).tail(20).mean()),
    }

    factor_rows = []
    for code, s in fp["factor_summaries"].items():
        ic = s.get("analysis", {}).get("ic_series", {}).get("windows", {})
        dd = s.get("analysis", {}).get("drawdown", {}).get("windows", {})
        exp = s.get("style_exposure", {}) or {}
        factor_rows.append(
            {
                "factor": code,
                "display_name": s.get("display_name"),
                "category": s.get("category"),
                "coverage20": (s.get("windows", {}).get("20") or {}).get("coverage"),
                "ic20": (ic.get("20") or {}).get("mean"),
                "ir20": (ic.get("20") or {}).get("ir"),
                "ic60": (ic.get("60") or {}).get("mean"),
                "ir60": (ic.get("60") or {}).get("ir"),
                "ic120": (ic.get("120") or {}).get("mean"),
                "ir120": (ic.get("120") or {}).get("ir"),
                "latest_ic": s.get("analysis", {}).get("ic_series", {}).get("latest"),
                "top_relative_dd20": (dd.get("20") or {}).get("group_top_relative_drawdown"),
                "long_short_dd20": (dd.get("20") or {}).get("long_short_drawdown"),
                "size_exposure": exp.get("size"),
                "beta_exposure": exp.get("beta"),
                "value_btop_exposure": exp.get("value_btop"),
                "earnings_yield_exposure": exp.get("earnings_yield"),
                "growth_exposure": exp.get("growth"),
            }
        )

    factors = pd.DataFrame(factor_rows)
    factors["small_cap_alignment"] = -factors["size_exposure"]
    factors["recent_score"] = (
        factors["ic20"].fillna(0) * 0.35
        + factors["ic60"].fillna(0) * 0.45
        + factors["ic120"].fillna(0) * 0.20
    )
    liquid = factors[(factors["coverage20"].fillna(0) >= 0.98) & factors["size_exposure"].notna()].copy()
    small_aligned = liquid[
        (liquid["size_exposure"] <= -0.05)
        & (liquid["ic20"] > 0)
        & (liquid["ic60"] > 0)
    ].copy()
    small_aligned["selection_score"] = (
        small_aligned["recent_score"]
        + small_aligned["small_cap_alignment"].clip(lower=0) * 0.08
        + small_aligned["ir60"].fillna(0) * 0.02
        + small_aligned["top_relative_dd20"].fillna(-1).clip(lower=-0.3) * 0.05
    )

    summary = {
        "asof_date": ASOF,
        "feature_pack_hash": fp.get("feature_pack_hash"),
        "resource_manifest_hash_in_file": rm.get("resource_manifest_hash"),
        "universe_count": len(members),
        "size_groups": {
            "small_count": len(small),
            "large_count": len(large),
            "small_size_mean": float(size_now.reindex(small).mean()),
            "large_size_mean": float(size_now.reindex(large).mean()),
            "small_size_threshold_q20": float(q20),
            "large_size_threshold_q80": float(q80),
        },
        "small_vs_large_return_windows": windows,
        "turnover": turnover_stats,
        "market_state": fp["market_state"],
        "style_state": fp["style_state"]["styles"]["small_cap"],
        "top_small_aligned_factors": small_aligned.sort_values("selection_score", ascending=False)
        .head(25)
        .replace({np.nan: None})
        .to_dict(orient="records"),
        "size_category_factors": factors[factors["category"] == "size"]
        .sort_values(["recent_score"], ascending=False)
        .replace({np.nan: None})
        .to_dict(orient="records"),
        "large_cap_or_rejected_risk_factors": factors[
            ((factors["size_exposure"] >= 0.20) | (factors["ic20"] < -0.05))
            & factors["coverage20"].fillna(0).ge(0.9)
        ]
        .sort_values(["ic20", "size_exposure"], ascending=[True, False])
        .head(20)
        .replace({np.nan: None})
        .to_dict(orient="records"),
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(OUT.relative_to(ROOT)), "universe_count": len(members)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
