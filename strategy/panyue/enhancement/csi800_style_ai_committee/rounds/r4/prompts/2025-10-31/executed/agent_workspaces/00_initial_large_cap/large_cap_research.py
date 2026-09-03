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
WORKSPACE = Path(__file__).resolve().parent
ASOF = "2025-10-30"
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-10-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-10-31.json"

MATRIX_META = [
    ROOT / ".data/matrix/mkt_cn_eq_stock_barra_cne5_1d_size.md",
    ROOT / ".data/matrix/ricequant_cn_eq_stock_quote_1d_close.md",
    ROOT / ".data/matrix/ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member.md",
    ROOT / ".data/matrix/gild_cn_eq_stock_industry_zx1_firstindustrycode.md",
]


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _window_metric(summary: dict, section: str, metric: str, window: str) -> float | None:
    try:
        return summary["analysis"][section]["windows"][window][metric]
    except KeyError:
        return None


def build_factor_screen(feature_pack: dict) -> pd.DataFrame:
    rows = []
    for code, summary in feature_pack["factor_summaries"].items():
        ic = summary.get("analysis", {}).get("ic_series", {})
        dd = summary.get("analysis", {}).get("drawdown", {})
        rows.append(
            {
                "factor": code,
                "display_name": summary.get("display_name"),
                "category": summary.get("category"),
                "status": summary.get("status"),
                "source_path": summary.get("source_path"),
                "score_path": summary.get("score_path"),
                "n_symbols": summary.get("n_symbols"),
                "latest_non_null": summary.get("latest_non_null"),
                "coverage_20": summary.get("windows", {}).get("20", {}).get("coverage"),
                "coverage_60": summary.get("windows", {}).get("60", {}).get("coverage"),
                "coverage_120": summary.get("windows", {}).get("120", {}).get("coverage"),
                "size_exposure": summary.get("style_exposure", {}).get("size"),
                "beta_exposure": summary.get("style_exposure", {}).get("beta"),
                "growth_exposure": summary.get("style_exposure", {}).get("growth"),
                "earnings_yield_exposure": summary.get("style_exposure", {}).get("earnings_yield"),
                "value_btop_exposure": summary.get("style_exposure", {}).get("value_btop"),
                "ic_latest": ic.get("latest"),
                "ic20_mean": _window_metric(summary, "ic_series", "mean", "20"),
                "ic20_ir": _window_metric(summary, "ic_series", "ir", "20"),
                "ic60_mean": _window_metric(summary, "ic_series", "mean", "60"),
                "ic60_ir": _window_metric(summary, "ic_series", "ir", "60"),
                "ic120_mean": _window_metric(summary, "ic_series", "mean", "120"),
                "ic120_ir": _window_metric(summary, "ic_series", "ir", "120"),
                "top_rel_dd20": _window_metric(summary, "drawdown", "group_top_relative_drawdown", "20"),
                "top_rel_dd60": _window_metric(summary, "drawdown", "group_top_relative_drawdown", "60"),
                "top_rel_dd120": _window_metric(summary, "drawdown", "group_top_relative_drawdown", "120"),
            }
        )
    df = pd.DataFrame(rows)
    numeric_cols = [c for c in df.columns if c not in {"factor", "display_name", "category", "status", "source_path", "score_path"}]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["large_cap_candidate_score"] = (
        df["size_exposure"].fillna(-1.0) * 1.25
        + df["ic20_mean"].fillna(0.0) * 1.00
        + df["ic60_mean"].fillna(0.0) * 0.75
        + df["ic120_mean"].fillna(0.0) * 0.50
        + df["coverage_20"].fillna(0.0) * 0.05
    )
    return df.sort_values("large_cap_candidate_score", ascending=False)


def compound_return(series: pd.Series) -> float:
    return float((1.0 + series.dropna()).prod() - 1.0)


def build_size_style_windows() -> tuple[pd.DataFrame, pd.DataFrame]:
    # The caller has read the paired .md files before MatrixAdapter access.
    for md_path in MATRIX_META:
        md_path.read_text(encoding="utf-8")

    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", code_style="ricequant", auto_update=False)
    start = "2024-10-01"
    close = adapter.load_panel("ricequant_cn_eq_stock_quote_1d_close", start=start, end=ASOF)
    size = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_size", start=start, end=ASOF)
    member = adapter.load_state_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=ASOF,
        calendar=close.index,
    )
    industry = adapter.state_at("gild_cn_eq_stock_industry_zx1_firstindustrycode", ASOF)

    common_cols = sorted(set(close.columns) & set(size.columns) & set(member.columns))
    close = close[common_cols].sort_index()
    size = size[common_cols].reindex(close.index)
    member = member[common_cols].reindex(close.index).fillna(0)
    returns = close.pct_change()

    daily_rows = []
    for i in range(1, len(close.index)):
        prev_date = close.index[i - 1]
        cur_date = close.index[i]
        active = member.loc[prev_date].eq(1)
        prev_size = size.loc[prev_date].where(active).dropna()
        if prev_size.size < 100:
            continue
        q20 = prev_size.quantile(0.2)
        q80 = prev_size.quantile(0.8)
        top = prev_size.index[prev_size >= q80]
        bottom = prev_size.index[prev_size <= q20]
        ret = returns.loc[cur_date]
        top_ret = ret.reindex(top).replace([np.inf, -np.inf], np.nan).mean()
        bottom_ret = ret.reindex(bottom).replace([np.inf, -np.inf], np.nan).mean()
        all_ret = ret.where(active).replace([np.inf, -np.inf], np.nan).mean()
        daily_rows.append(
            {
                "date": cur_date,
                "top_large_ret": top_ret,
                "bottom_small_ret": bottom_ret,
                "large_minus_small_ret": top_ret - bottom_ret,
                "all_csi800_equal_ret": all_ret,
                "active_count": int(active.sum()),
                "top_count": int(len(top)),
                "bottom_count": int(len(bottom)),
            }
        )

    daily = pd.DataFrame(daily_rows).set_index("date")
    window_rows = []
    for window in [20, 60, 120, 252]:
        sub = daily.tail(window)
        window_rows.append(
            {
                "window": window,
                "rows": int(len(sub)),
                "large_top_return": compound_return(sub["top_large_ret"]),
                "small_bottom_return": compound_return(sub["bottom_small_ret"]),
                "large_minus_small_return": compound_return(sub["large_minus_small_ret"]),
                "large_minus_small_mean_daily": float(sub["large_minus_small_ret"].mean()),
                "large_minus_small_vol_daily": float(sub["large_minus_small_ret"].std()),
                "large_minus_small_hit_rate": float((sub["large_minus_small_ret"] > 0).mean()),
                "all_csi800_equal_return": compound_return(sub["all_csi800_equal_ret"]),
                "avg_active_count": float(sub["active_count"].mean()),
            }
        )
    windows = pd.DataFrame(window_rows)

    asof_member = member.loc[pd.Timestamp(ASOF)].eq(1)
    asof_size = size.loc[pd.Timestamp(ASOF)].where(asof_member).dropna()
    q20 = asof_size.quantile(0.2)
    q80 = asof_size.quantile(0.8)
    size_bucket = pd.Series(index=asof_size.index, dtype="object")
    size_bucket.loc[asof_size.index[asof_size >= q80]] = "top_large"
    size_bucket.loc[asof_size.index[asof_size <= q20]] = "bottom_small"
    size_bucket = size_bucket.dropna()
    ind = industry.reindex(size_bucket.index).astype("string")
    industry_df = (
        pd.DataFrame({"bucket": size_bucket, "industry": ind})
        .dropna()
        .groupby(["bucket", "industry"])
        .size()
        .rename("count")
        .reset_index()
    )
    industry_df["bucket_total"] = industry_df.groupby("bucket")["count"].transform("sum")
    industry_df["weight_equal"] = industry_df["count"] / industry_df["bucket_total"]
    industry_df = industry_df.sort_values(["bucket", "weight_equal"], ascending=[True, False])
    return windows, industry_df


def main() -> None:
    feature_pack = _read_json(FEATURE_PACK)
    resource_manifest = _read_json(RESOURCE_MANIFEST)
    factor_screen = build_factor_screen(feature_pack)
    windows, industry_by_bucket = build_size_style_windows()

    factor_screen.to_csv(WORKSPACE / "factor_large_cap_screen.csv", index=False)
    windows.to_csv(WORKSPACE / "size_style_windows.csv", index=False)
    industry_by_bucket.to_csv(WORKSPACE / "size_bucket_industry.csv", index=False)

    positive_size = factor_screen[factor_screen["size_exposure"].fillna(-9) > 0.05]
    negative_size_recent = factor_screen[
        (factor_screen["size_exposure"].fillna(0) < -0.20) & (factor_screen["ic20_mean"].fillna(0) > 0.05)
    ]
    summary = {
        "asof_date": feature_pack["asof_date"],
        "rebalance_date": feature_pack["rebalance_date"],
        "feature_pack_hash": feature_pack["feature_pack_hash"],
        "resource_manifest_hash": resource_manifest["resource_manifest_hash"],
        "market_state": feature_pack["market_state"],
        "large_cap_style_state": feature_pack["style_state"]["styles"]["large_cap"],
        "top_positive_size_factors": positive_size.head(25).replace({np.nan: None}).to_dict(orient="records"),
        "recent_small_cap_or_negative_size_winners": negative_size_recent.head(15).replace({np.nan: None}).to_dict(orient="records"),
        "size_style_windows": windows.replace({np.nan: None}).to_dict(orient="records"),
        "top_industries_by_size_bucket": industry_by_bucket.groupby("bucket").head(8).replace({np.nan: None}).to_dict(orient="records"),
        "read_paths": [
            str(FEATURE_PACK.relative_to(ROOT)),
            str(RESOURCE_MANIFEST.relative_to(ROOT)),
            *[str(p.relative_to(ROOT)) for p in MATRIX_META],
        ],
    }
    (WORKSPACE / "large_cap_research_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"ok": True, "workspace": str(WORKSPACE.relative_to(ROOT))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
