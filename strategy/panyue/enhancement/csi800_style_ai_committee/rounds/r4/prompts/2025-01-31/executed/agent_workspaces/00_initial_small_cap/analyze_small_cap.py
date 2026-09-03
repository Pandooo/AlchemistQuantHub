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

import pandas as pd

from quant_core.data.adapter import MatrixAdapter


ROOT = Path(__file__).resolve().parents[12]
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2025-01-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2025-01-31.json"
OUT_DIR = Path(__file__).resolve().parent


def get_nested(obj: dict, *keys, default=None):
    cur = obj
    for key in keys:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def compounded_return(series: pd.Series) -> float | None:
    valid = series.dropna()
    if valid.empty:
        return None
    return float((1.0 + valid).prod() - 1.0)


def annualized_vol(series: pd.Series) -> float | None:
    valid = series.dropna()
    if len(valid) < 2:
        return None
    return float(valid.std(ddof=0) * (252 ** 0.5))


def max_drawdown_from_returns(series: pd.Series) -> float | None:
    valid = series.dropna()
    if valid.empty:
        return None
    nav = (1.0 + valid).cumprod()
    dd = nav / nav.cummax() - 1.0
    return float(dd.min())


def compute_style_windows(fp: dict) -> dict:
    asof_date = fp["asof_date"]
    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", auto_update=False)
    start = "2024-01-01"
    close = adapter.load_panel("ricequant_cn_eq_stock_quote_1d_close", start=start, end=asof_date)
    size = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_size", start=start, end=asof_date)
    member = adapter.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=asof_date,
    )
    turnover = adapter.load_panel("ricequant_cn_eq_stock_turnover_1d_month", start=start, end=asof_date)

    common_cols = sorted(set(close.columns) & set(size.columns) & set(member.columns))
    close = close[common_cols].sort_index()
    size = size.reindex(index=close.index, columns=common_cols)
    member = member.reindex(index=close.index, columns=common_cols).fillna(0.0)
    turnover = turnover.reindex(index=close.index, columns=common_cols)

    returns = close.pct_change(fill_method=None).replace([float("inf"), float("-inf")], pd.NA).astype(float)
    size_lag = size.shift(1)
    member_lag = member.shift(1).fillna(0.0) > 0.5

    rows = []
    group_snapshots = {}
    for dt in returns.index[1:]:
        r = returns.loc[dt]
        s = size_lag.loc[dt]
        m = member_lag.loc[dt]
        eligible = m & r.notna() & s.notna()
        if eligible.sum() < 100:
            continue
        s_eligible = s[eligible]
        q20 = s_eligible.quantile(0.2)
        q80 = s_eligible.quantile(0.8)
        small = eligible & (s <= q20)
        large = eligible & (s >= q80)
        universe = eligible
        row = {
            "date": dt,
            "small_ret": r[small].mean(),
            "large_ret": r[large].mean(),
            "universe_ret": r[universe].mean(),
            "small_n": int(small.sum()),
            "large_n": int(large.sum()),
            "universe_n": int(universe.sum()),
            "small_size_median": float(s[small].median()),
            "large_size_median": float(s[large].median()),
            "small_turnover_median": float(turnover.loc[dt, small].median()),
            "large_turnover_median": float(turnover.loc[dt, large].median()),
            "universe_turnover_median": float(turnover.loc[dt, universe].median()),
        }
        rows.append(row)
        group_snapshots[dt] = {
            "small_symbols": list(pd.Index(common_cols)[small.to_numpy()]),
            "large_symbols": list(pd.Index(common_cols)[large.to_numpy()]),
        }

    style = pd.DataFrame(rows).set_index("date").sort_index()
    style["small_minus_large"] = style["small_ret"] - style["large_ret"]
    style["small_minus_universe"] = style["small_ret"] - style["universe_ret"]
    style.to_csv(OUT_DIR / "small_vs_large_style_returns.csv")

    latest_date = style.index.max()
    windows = {}
    for n in (20, 60, 120, 252):
        tail = style.tail(n)
        windows[str(n)] = {
            "rows": int(len(tail)),
            "small_return": compounded_return(tail["small_ret"]),
            "large_return": compounded_return(tail["large_ret"]),
            "universe_return": compounded_return(tail["universe_ret"]),
            "small_minus_large_return": compounded_return(tail["small_minus_large"]),
            "small_minus_universe_return": compounded_return(tail["small_minus_universe"]),
            "small_minus_large_ann_vol": annualized_vol(tail["small_minus_large"]),
            "small_minus_universe_ann_vol": annualized_vol(tail["small_minus_universe"]),
            "small_minus_large_max_drawdown": max_drawdown_from_returns(tail["small_minus_large"]),
            "small_minus_universe_max_drawdown": max_drawdown_from_returns(tail["small_minus_universe"]),
        }

    latest = style.loc[latest_date].to_dict()
    return {
        "start": start,
        "asof_date": asof_date,
        "last_observed_date": str(latest_date.date()),
        "method": "Daily CSI800 members are split by prior-day CNE5 size exposure: bottom 20% as small-cap, top 20% as large-cap; returns use next daily close return available before asof.",
        "windows": windows,
        "latest_group_snapshot": latest,
        "data_notes": [
            "ricequant_cn_eq_stock_quote_1d_close is unadjusted close per metadata; this style-return lens is a regime diagnostic, not a replay backtest.",
            "CNE5 size matrix metadata states exposure data are available through 2026-05-28; this script clips observations at asof_date.",
        ],
    }


def main() -> None:
    fp = json.loads(FEATURE_PACK.read_text(encoding="utf-8"))
    manifest = json.loads(RESOURCE_MANIFEST.read_text(encoding="utf-8"))

    rows = []
    for code, item in fp["factor_summaries"].items():
        analysis = item.get("analysis", {})
        ic = analysis.get("ic_series", {})
        dd = analysis.get("drawdown", {})
        windows = item.get("windows", {})
        exposures = item.get("style_exposure", {})
        rows.append(
            {
                "factor": code,
                "display_name": item.get("display_name"),
                "category": item.get("category"),
                "status": item.get("status"),
                "source_path": item.get("source_path"),
                "score_path": item.get("score_path"),
                "latest_non_null": item.get("latest_non_null"),
                "coverage_20": get_nested(windows, "20", "coverage"),
                "coverage_60": get_nested(windows, "60", "coverage"),
                "coverage_120": get_nested(windows, "120", "coverage"),
                "size_exposure": exposures.get("size"),
                "small_cap_exposure": None if exposures.get("size") is None else -exposures.get("size"),
                "beta_exposure": exposures.get("beta"),
                "growth_exposure": exposures.get("growth"),
                "value_btop_exposure": exposures.get("value_btop"),
                "earnings_yield_exposure": exposures.get("earnings_yield"),
                "ic_latest": ic.get("latest"),
                "ic_mean_20": get_nested(ic, "windows", "20", "mean"),
                "ic_ir_20": get_nested(ic, "windows", "20", "ir"),
                "ic_mean_60": get_nested(ic, "windows", "60", "mean"),
                "ic_ir_60": get_nested(ic, "windows", "60", "ir"),
                "ic_mean_120": get_nested(ic, "windows", "120", "mean"),
                "ic_ir_120": get_nested(ic, "windows", "120", "ir"),
                "top_dd_20": get_nested(dd, "windows", "20", "group_top_relative_drawdown"),
                "top_dd_60": get_nested(dd, "windows", "60", "group_top_relative_drawdown"),
                "top_dd_120": get_nested(dd, "windows", "120", "group_top_relative_drawdown"),
                "ls_dd_20": get_nested(dd, "windows", "20", "long_short_drawdown"),
                "ls_dd_60": get_nested(dd, "windows", "60", "long_short_drawdown"),
                "ls_dd_120": get_nested(dd, "windows", "120", "long_short_drawdown"),
            }
        )

    df = pd.DataFrame(rows)
    numeric_cols = [c for c in df.columns if c not in {"factor", "display_name", "category", "status", "source_path", "score_path"}]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    valid = df[(df["status"] == "ok") & (df["latest_non_null"] >= 760)].copy()
    valid["ic_blend"] = valid[["ic_mean_20", "ic_mean_60", "ic_mean_120"]].mul([0.25, 0.45, 0.30], axis=1).sum(axis=1)
    valid["drawdown_penalty"] = valid[["top_dd_20", "top_dd_60", "top_dd_120"]].min(axis=1).abs()
    valid["coverage_min"] = valid[["coverage_20", "coverage_60", "coverage_120"]].min(axis=1)

    # This is a research screen, not an optimizer: it ranks candidates for review.
    valid["small_cap_research_score"] = (
        valid["small_cap_exposure"].fillna(0) * 0.45
        + valid["ic_blend"].fillna(0) * 1.00
        + valid["ic_ir_60"].fillna(0) * 0.10
        - valid["drawdown_penalty"].fillna(0.20) * 0.35
        - valid["beta_exposure"].abs().fillna(0) * 0.05
        + (valid["coverage_min"].fillna(0) - 0.95) * 0.20
    )

    top_small = valid.sort_values(["small_cap_exposure", "ic_blend"], ascending=[False, False]).head(35)
    top_research = valid.sort_values("small_cap_research_score", ascending=False).head(35)
    rejected_risk = valid.sort_values(["small_cap_exposure", "drawdown_penalty"], ascending=[False, False]).head(25)
    size_category = valid[valid["category"].eq("size")].sort_values("small_cap_exposure", ascending=False)
    liquidity = valid[valid["category"].eq("liquidity")].sort_values("small_cap_research_score", ascending=False)
    momentum = valid[valid["category"].eq("momentum")].sort_values("small_cap_research_score", ascending=False)

    output_cols = [
        "factor",
        "display_name",
        "category",
        "small_cap_research_score",
        "small_cap_exposure",
        "size_exposure",
        "beta_exposure",
        "ic_blend",
        "ic_mean_20",
        "ic_ir_20",
        "ic_mean_60",
        "ic_ir_60",
        "ic_mean_120",
        "ic_ir_120",
        "top_dd_20",
        "top_dd_60",
        "top_dd_120",
        "ls_dd_60",
        "coverage_min",
        "source_path",
        "score_path",
    ]
    for name, table in {
        "top_small_cap_exposure.csv": top_small,
        "top_small_cap_research_score.csv": top_research,
        "size_category.csv": size_category,
        "liquidity_small_cap_screen.csv": liquidity,
        "momentum_small_cap_screen.csv": momentum,
        "small_cap_high_drawdown_watchlist.csv": rejected_risk,
    }.items():
        table[output_cols].to_csv(OUT_DIR / name, index=False)

    style_windows = compute_style_windows(fp)

    audit = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "feature_pack_hash": fp["feature_pack_hash"],
        "resource_manifest_hash": manifest["resource_manifest_hash"],
        "factor_count": len(df),
        "valid_factor_count": len(valid),
        "factor_categories": fp["factor_pool"]["categories"],
        "market_state": fp["market_state"],
        "small_cap_style_state": fp["style_state"]["styles"]["small_cap"],
        "small_vs_large_style_windows": style_windows,
        "top_small_cap_exposure": top_small[output_cols].head(12).to_dict(orient="records"),
        "top_research_score": top_research[output_cols].head(12).to_dict(orient="records"),
        "size_category": size_category[output_cols].to_dict(orient="records"),
        "liquidity_top": liquidity[output_cols].head(10).to_dict(orient="records"),
        "momentum_top": momentum[output_cols].head(10).to_dict(orient="records"),
        "high_drawdown_watchlist": rejected_risk[output_cols].head(10).to_dict(orient="records"),
    }
    (OUT_DIR / "small_cap_research_summary.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
