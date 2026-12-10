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


def find_repo_root(path: Path) -> Path:
    for parent in [path, *path.parents]:
        if (parent / "pyproject.toml").exists() and (parent / "strategy").exists():
            return parent
    raise RuntimeError("repo root not found")


ROOT = find_repo_root(Path(__file__).resolve())
FEATURE_PACK = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/feature_packs/2024-07-31.json"
RESOURCE_MANIFEST = ROOT / "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/resource_manifests/2024-07-31.json"
OUT = Path(__file__).with_name("small_cap_research_summary.json")
ASOF = "2024-07-30"


def safe_get(d, path, default=None):
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def factor_row(code, summary):
    analysis = summary.get("analysis", {})
    ic = analysis.get("ic_series", {})
    dd = analysis.get("drawdown", {})
    return {
        "factor": code,
        "display_name": summary.get("display_name"),
        "category": summary.get("category"),
        "score_path": summary.get("score_path"),
        "source_path": summary.get("source_path"),
        "latest_non_null": summary.get("latest_non_null"),
        "coverage_20": safe_get(summary, ["windows", "20", "coverage"]),
        "coverage_60": safe_get(summary, ["windows", "60", "coverage"]),
        "coverage_120": safe_get(summary, ["windows", "120", "coverage"]),
        "ic_latest": ic.get("latest"),
        "ic_mean_20": safe_get(ic, ["windows", "20", "mean"]),
        "ic_mean_60": safe_get(ic, ["windows", "60", "mean"]),
        "ic_mean_120": safe_get(ic, ["windows", "120", "mean"]),
        "ic_std_60": safe_get(ic, ["windows", "60", "std"]),
        "top_rel_dd_20": safe_get(dd, ["windows", "20", "group_top_relative_drawdown"]),
        "top_rel_dd_60": safe_get(dd, ["windows", "60", "group_top_relative_drawdown"]),
        "top_rel_dd_120": safe_get(dd, ["windows", "120", "group_top_relative_drawdown"]),
        "ls_dd_60": safe_get(dd, ["windows", "60", "long_short_drawdown"]),
        "beta_exp": safe_get(summary, ["style_exposure", "beta"]),
        "size_exp": safe_get(summary, ["style_exposure", "size"]),
        "growth_exp": safe_get(summary, ["style_exposure", "growth"]),
        "earnings_yield_exp": safe_get(summary, ["style_exposure", "earnings_yield"]),
        "value_btop_exp": safe_get(summary, ["style_exposure", "value_btop"]),
    }


def sort_key_small_alpha(row):
    ic60 = row["ic_mean_60"] if row["ic_mean_60"] is not None else -99
    ic20 = row["ic_mean_20"] if row["ic_mean_20"] is not None else -99
    size = row["size_exp"] if row["size_exp"] is not None else 0
    coverage = row["coverage_60"] if row["coverage_60"] is not None else 0
    return (ic60 + 0.5 * ic20 - 0.15 * abs(size) + 0.05 * coverage)


def max_drawdown(series: pd.Series) -> float | None:
    if series.empty:
        return None
    nav = (1.0 + series.fillna(0.0)).cumprod()
    dd = nav / nav.cummax() - 1.0
    return float(dd.min())


def annualized_vol(series: pd.Series) -> float | None:
    clean = series.dropna()
    if len(clean) < 2:
        return None
    return float(clean.std(ddof=1) * np.sqrt(252))


def window_perf(series: pd.Series, n: int) -> dict:
    tail = series.dropna().tail(n)
    if tail.empty:
        return {"rows": 0, "cum_return": None, "ann_vol": None, "max_drawdown": None}
    return {
        "rows": int(len(tail)),
        "cum_return": float((1.0 + tail).prod() - 1.0),
        "ann_vol": annualized_vol(tail),
        "max_drawdown": max_drawdown(tail),
    }


def compute_small_style_proxy() -> dict:
    adapter = MatrixAdapter(matrix_root=ROOT / ".data/matrix", auto_update=False)
    start = "2023-06-01"
    end = ASOF
    size = adapter.load_panel("mkt_cn_eq_stock_barra_cne5_1d_size", start=start, end=end)
    close = adapter.load_panel("ricequant_cn_eq_stock_quote_1d_close", start=start, end=end)
    member = adapter.load_panel(
        "ricequant_cn_eq_stock_universe_1d_index_000906_xshg_member",
        start=start,
        end=end,
    )
    turnover = adapter.load_panel("ricequant_cn_eq_stock_turnover_1d_month", start=start, end=end)

    dates = close.index.intersection(size.index).intersection(member.index)
    close = close.loc[dates].sort_index()
    size = size.loc[dates].reindex(columns=close.columns)
    member = member.loc[dates].reindex(columns=close.columns).fillna(0)
    turnover = turnover.reindex(index=dates, columns=close.columns)
    returns = close.pct_change(fill_method=None)

    small_ret = []
    large_ret = []
    small_turnover_median = []
    large_turnover_median = []
    small_size_mean = []
    large_size_mean = []
    out_dates = []
    for i in range(1, len(dates)):
        prev = dates[i - 1]
        today = dates[i]
        eligible = (member.loc[prev] > 0) & size.loc[prev].notna() & returns.loc[today].notna()
        if int(eligible.sum()) < 100:
            continue
        s = size.loc[prev, eligible]
        lo = s.quantile(0.3)
        hi = s.quantile(0.7)
        small_cols = s.index[s <= lo]
        large_cols = s.index[s >= hi]
        if len(small_cols) == 0 or len(large_cols) == 0:
            continue
        out_dates.append(today)
        small_ret.append(float(returns.loc[today, small_cols].mean()))
        large_ret.append(float(returns.loc[today, large_cols].mean()))
        small_turnover_median.append(float(turnover.loc[prev, small_cols].median(skipna=True)))
        large_turnover_median.append(float(turnover.loc[prev, large_cols].median(skipna=True)))
        small_size_mean.append(float(size.loc[prev, small_cols].mean()))
        large_size_mean.append(float(size.loc[prev, large_cols].mean()))

    idx = pd.DatetimeIndex(out_dates, name="date")
    style = pd.DataFrame(
        {
            "small_equal_weight_return": small_ret,
            "large_equal_weight_return": large_ret,
            "small_minus_large": np.array(small_ret) - np.array(large_ret),
            "small_turnover_median": small_turnover_median,
            "large_turnover_median": large_turnover_median,
            "small_size_mean": small_size_mean,
            "large_size_mean": large_size_mean,
        },
        index=idx,
    )
    latest = style.tail(1).to_dict(orient="records")[0] if not style.empty else {}
    return {
        "method": "每日用前一交易日CSI800成分内CNE5 size底部30%等权代表小盘、顶部30%等权代表大盘，使用下一交易日未复权close收益做历史风格表现代理。",
        "rows": int(len(style)),
        "latest_date": str(style.index[-1].date()) if not style.empty else None,
        "latest": latest,
        "windows": {
            "20": window_perf(style["small_minus_large"], 20),
            "60": window_perf(style["small_minus_large"], 60),
            "120": window_perf(style["small_minus_large"], 120),
            "240": window_perf(style["small_minus_large"], 240),
        },
        "turnover_windows": {
            str(n): {
                "small_median_mean": float(style["small_turnover_median"].tail(n).mean()),
                "large_median_mean": float(style["large_turnover_median"].tail(n).mean()),
                "small_minus_large_median_mean": float(
                    (style["small_turnover_median"] - style["large_turnover_median"]).tail(n).mean()
                ),
            }
            for n in [20, 60, 120, 240]
            if not style.empty
        },
        "data_note": "close matrix in manifest is unadjusted; this is a style-state proxy, not a deterministic backtest or portfolio optimization.",
    }


def main():
    fp = json.loads(FEATURE_PACK.read_text())
    rm = json.loads(RESOURCE_MANIFEST.read_text())
    rows = [factor_row(code, s) for code, s in fp["factor_summaries"].items() if s.get("status") == "ok"]

    small_exposure = sorted(rows, key=lambda r: (r["size_exp"] if r["size_exp"] is not None else 9))[:30]
    small_positive_ic = [
        r for r in small_exposure
        if (r["ic_mean_60"] is not None and r["ic_mean_60"] > 0)
        or (r["ic_mean_20"] is not None and r["ic_mean_20"] > 0)
    ]
    small_positive_ic = sorted(small_positive_ic, key=sort_key_small_alpha, reverse=True)[:20]

    by_category = {}
    for r in rows:
        cat = r["category"] or "unknown"
        by_category.setdefault(cat, []).append(r)
    category_top = {
        cat: sorted(vals, key=lambda r: (r["ic_mean_60"] if r["ic_mean_60"] is not None else -99), reverse=True)[:8]
        for cat, vals in sorted(by_category.items())
    }

    # Candidate-relevant factors and common traps for direct evidence extraction.
    focus_codes = [
        "AMOUNT_1M",
        "AMOUNT_MONTHEND",
        "FLOAT_MARKET_CAP",
        "MARKET_CAP",
        "NEGOTIABLE_MARKET_CAP",
        "STOM_1M",
        "STOQ_3M",
        "STOA_12M",
        "ILLIQUIDITY",
        "REVERSE_1M",
        "BP_LOG_OLS_RESID",
        "BP_MRQ",
        "ABCM_V3_LONG",
        "ABCM_V3_SHORT",
        "CMC",
    ]
    focus = {r["factor"]: r for r in rows if r["factor"] in focus_codes}

    output = {
        "asof_date": fp["asof_date"],
        "rebalance_date": fp["rebalance_date"],
        "universe": fp["universe"],
        "factor_pool": fp["factor_pool"],
        "small_cap_style_state": fp["style_state"]["styles"]["small_cap"],
        "market_state": fp["market_state"],
        "resource_manifest_observed_hash": rm.get("resource_manifest_hash"),
        "matrix_resources": [
            {
                "name": r.get("name"),
                "role": r.get("role"),
                "metadata_md": r.get("metadata_md"),
                "max_observed_date": r.get("max_observed_date"),
            }
            for r in rm["resources"]
            if r.get("source_type") == "matrix"
        ],
        "strongest_negative_size_exposure": small_exposure,
        "small_exposure_with_positive_recent_ic": small_positive_ic,
        "category_top_by_ic60": category_top,
        "focus_factors": focus,
        "small_style_return_proxy": compute_small_style_proxy(),
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2))
    print(OUT)


if __name__ == "__main__":
    main()
