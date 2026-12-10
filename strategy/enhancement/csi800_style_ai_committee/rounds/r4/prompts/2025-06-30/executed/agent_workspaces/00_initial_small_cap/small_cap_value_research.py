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


ROOT = Path("/Users/panyue/Projects/AlchemistQuantHub")
ASOF = pd.Timestamp("2025-06-27")
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-06-30.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-06-30.json"
OUT = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/prompts/2025-06-30/executed/agent_workspaces/00_initial_small_cap/small_cap_research_summary.json"


def read_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def normalize_matrix_index(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.index, pd.MultiIndex):
        names = list(df.index.names)
        ann_level = "ann_date" if "ann_date" in names else names[0]
        biz_level = "biz_date" if "biz_date" in names else names[-1]
        ann = pd.to_datetime(df.index.get_level_values(ann_level))
        biz = pd.to_datetime(df.index.get_level_values(biz_level))
        mask = (ann <= ASOF) & (biz <= ASOF)
        tmp = df.loc[mask].copy()
        tmp.index = pd.to_datetime(tmp.index.get_level_values(biz_level))
        tmp = tmp.groupby(level=0).last().sort_index()
        return tmp
    out = df.copy()
    out.index = pd.to_datetime(out.index)
    return out.loc[out.index <= ASOF].sort_index()


def load_matrix(name: str) -> pd.DataFrame:
    return normalize_matrix_index(pd.read_parquet(ROOT / ".data/matrix" / f"{name}.parquet"))


def max_drawdown(nav: pd.Series) -> float:
    if nav.empty:
        return np.nan
    dd = nav / nav.cummax() - 1.0
    return float(dd.min())


def annualized_return(ret: pd.Series) -> float:
    ret = ret.dropna()
    if ret.empty:
        return np.nan
    return float((1.0 + ret).prod() ** (252.0 / len(ret)) - 1.0)


def realized_vol(ret: pd.Series) -> float:
    ret = ret.dropna()
    if len(ret) < 2:
        return np.nan
    return float(ret.std() * np.sqrt(252.0))


def style_rotation_stats() -> dict:
    close = load_matrix("ricequant_cn_eq_stock_quote_1d_close")
    size = load_matrix("mkt_cn_eq_stock_barra_cne5_1d_size")
    universe = load_matrix("ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member")
    turnover = load_matrix("ricequant_cn_eq_stock_turnover_1d_month")

    dates = close.index.intersection(size.index).intersection(universe.index)
    close = close.loc[dates]
    size = size.loc[dates]
    universe = universe.loc[dates]

    stock_ret = close.pct_change()
    small_returns = []
    large_returns = []
    counts = []
    for i in range(1, len(dates)):
        prev_d = dates[i - 1]
        d = dates[i]
        member = universe.loc[prev_d].eq(1)
        exposure = size.loc[prev_d].where(member).dropna()
        returns = stock_ret.loc[d, exposure.index].dropna()
        exposure = exposure.reindex(returns.index).dropna()
        if len(exposure) < 100:
            continue
        q20, q80 = exposure.quantile([0.2, 0.8])
        small_names = exposure.index[exposure <= q20]
        large_names = exposure.index[exposure >= q80]
        small_returns.append((d, float(returns.reindex(small_names).mean())))
        large_returns.append((d, float(returns.reindex(large_names).mean())))
        counts.append((d, int(len(small_names)), int(len(large_names))))

    small = pd.Series(dict(small_returns)).sort_index()
    large = pd.Series(dict(large_returns)).sort_index()
    spread = (small - large).dropna()
    nav_spread = (1.0 + spread).cumprod()

    windows = {}
    for n in (20, 60, 120, 252):
        s = small.tail(n)
        l = large.tail(n)
        sp = spread.tail(n)
        windows[str(n)] = {
            "small_return": float((1.0 + s).prod() - 1.0),
            "large_return": float((1.0 + l).prod() - 1.0),
            "small_minus_large": float((1.0 + s).prod() / (1.0 + l).prod() - 1.0),
            "spread_ann_return": annualized_return(sp),
            "spread_vol": realized_vol(sp),
            "spread_max_drawdown": max_drawdown((1.0 + sp).cumprod()),
            "rows": int(len(sp)),
        }

    asof_size = size.loc[size.index.max()]
    asof_member = universe.loc[universe.index.max()].eq(1)
    asof_turnover = turnover.loc[turnover.index[turnover.index <= ASOF].max()]
    exposure = asof_size.where(asof_member).dropna()
    q20, q80 = exposure.quantile([0.2, 0.8])
    small_names = exposure.index[exposure <= q20]
    large_names = exposure.index[exposure >= q80]
    turnover_small = asof_turnover.reindex(small_names).dropna()
    turnover_large = asof_turnover.reindex(large_names).dropna()

    return {
        "style_windows": windows,
        "asof_counts": {
            "current_universe": int(asof_member.sum()),
            "small_bucket": int(len(small_names)),
            "large_bucket": int(len(large_names)),
            "last_common_date": str(dates.max().date()),
        },
        "asof_size_exposure": {
            "small_bucket_median": float(exposure.reindex(small_names).median()),
            "large_bucket_median": float(exposure.reindex(large_names).median()),
            "universe_median": float(exposure.median()),
        },
        "turnover_by_size_bucket": {
            "small_bucket_median": float(turnover_small.median()),
            "large_bucket_median": float(turnover_large.median()),
            "small_bucket_mean": float(turnover_small.mean()),
            "large_bucket_mean": float(turnover_large.mean()),
            "small_obs": int(turnover_small.count()),
            "large_obs": int(turnover_large.count()),
        },
    }


def summarize_factor_pool(feature_pack: dict) -> dict:
    rows = []
    for code, f in feature_pack["factor_summaries"].items():
        analysis = f.get("analysis", {}) or {}
        ic = ((analysis.get("ic_series") or {}).get("windows") or {})
        dd = ((analysis.get("drawdown") or {}).get("windows") or {})
        exp = f.get("style_exposure", {}) or {}
        rows.append(
            {
                "factor": code,
                "display_name": f.get("display_name"),
                "category": f.get("category"),
                "status": f.get("status"),
                "last_observed_date": f.get("last_observed_date"),
                "coverage_20": (f.get("windows", {}).get("20", {}) or {}).get("coverage"),
                "ic20": (ic.get("20", {}) or {}).get("mean"),
                "ir20": (ic.get("20", {}) or {}).get("ir"),
                "ic60": (ic.get("60", {}) or {}).get("mean"),
                "ir60": (ic.get("60", {}) or {}).get("ir"),
                "ic120": (ic.get("120", {}) or {}).get("mean"),
                "ir120": (ic.get("120", {}) or {}).get("ir"),
                "latest_ic": (analysis.get("ic_series") or {}).get("latest"),
                "topdd20": (dd.get("20", {}) or {}).get("group_top_relative_drawdown"),
                "topdd60": (dd.get("60", {}) or {}).get("group_top_relative_drawdown"),
                "lsdd120": (dd.get("120", {}) or {}).get("long_short_drawdown"),
                "size_exposure": exp.get("size"),
                "beta_exposure": exp.get("beta"),
                "growth_exposure": exp.get("growth"),
                "value_btop_exposure": exp.get("value_btop"),
                "earnings_yield_exposure": exp.get("earnings_yield"),
                "score_path": f.get("score_path"),
                "source_path": f.get("source_path"),
            }
        )
    df = pd.DataFrame(rows)
    numeric_cols = [
        "coverage_20",
        "ic20",
        "ir20",
        "ic60",
        "ir60",
        "ic120",
        "ir120",
        "latest_ic",
        "topdd20",
        "topdd60",
        "lsdd120",
        "size_exposure",
        "beta_exposure",
        "growth_exposure",
        "value_btop_exposure",
        "earnings_yield_exposure",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["small_affinity"] = -df["size_exposure"]
    df["ic_balance"] = df[["ic20", "ic60", "ic120"]].mean(axis=1)
    df["ir_balance"] = df[["ir20", "ir60", "ir120"]].mean(axis=1)
    df["drawdown_penalty"] = df[["topdd20", "topdd60"]].min(axis=1).abs()
    df["small_cap_score"] = (
        df["small_affinity"].fillna(0) * 1.0
        + df["ic_balance"].fillna(-0.1) * 3.0
        + df["ir_balance"].fillna(-0.2) * 0.25
        - df["drawdown_penalty"].fillna(0.2) * 0.5
    )

    valid = df[
        (df["status"].eq("ok"))
        & (df["coverage_20"].fillna(0) >= 0.95)
        & (df["ic20"].notna())
        & (df["size_exposure"].notna())
    ].copy()
    small_positive = valid[(valid["size_exposure"] < -0.05) & (valid["ic20"] > 0) & (valid["ic60"] > 0)]
    small_negative_recent = valid[(valid["size_exposure"] < -0.05) & (valid["ic20"] < 0)].sort_values("ic20")
    pure_large_or_liq = valid[(valid["size_exposure"] > 0.10) & (valid["ic20"] < 0)].sort_values("ic20")

    def records(frame: pd.DataFrame, n: int) -> list[dict]:
        cols = [
            "factor",
            "display_name",
            "category",
            "small_cap_score",
            "size_exposure",
            "beta_exposure",
            "ic20",
            "ic60",
            "ic120",
            "ir20",
            "ir60",
            "ir120",
            "topdd20",
            "topdd60",
            "lsdd120",
            "coverage_20",
            "last_observed_date",
        ]
        out = frame[cols].head(n).replace({np.nan: None}).to_dict("records")
        return out

    return {
        "top_small_cap_candidates": records(small_positive.sort_values("small_cap_score", ascending=False), 25),
        "top_by_ic_balance_with_negative_size": records(
            small_positive.sort_values(["ic_balance", "small_affinity"], ascending=[False, False]), 25
        ),
        "negative_recent_small_cap_exposed": records(small_negative_recent, 20),
        "large_or_liquidity_risk_factors": records(pure_large_or_liq, 20),
        "category_counts": df.groupby("category")["factor"].count().to_dict(),
        "stale_or_missing_analysis": df[df["last_observed_date"].ne("2025-06-27") | df["ic20"].isna()][
            ["factor", "category", "last_observed_date", "status", "score_path"]
        ].replace({np.nan: None}).to_dict("records"),
    }


def main() -> None:
    feature_pack = read_json(FEATURE_PACK)
    resource_manifest = read_json(RESOURCE_MANIFEST)
    out = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "market_state": feature_pack["market_state"],
        "style_state_small_cap": feature_pack["style_state"]["styles"]["small_cap"],
        "style_rotation": style_rotation_stats(),
        "factor_pool": summarize_factor_pool(feature_pack),
        "resource_count": len(resource_manifest["resources"]),
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
