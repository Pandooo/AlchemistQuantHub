from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("MPLCONFIGDIR", "/private/tmp/aqh_matplotlib_cache")

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[7]
ROUND_DIR = ROOT / "factor/research/panyue/rnn_multifreq_factor/rounds/r1"
FACTOR_DIR = ROUND_DIR / "factors"
OUT_DIR = ROUND_DIR / "analysis"
FACTORS = ("RNN_MS_MULTI", "RNN_MS_UNI")
HORIZON_DAYS = 10
PERIODS_PER_YEAR = 252 / HORIZON_DAYS


def _ann_return(returns: pd.Series) -> float:
    returns = returns.dropna()
    if returns.empty:
        return np.nan
    nav_end = float((1 + returns).prod())
    return nav_end ** (PERIODS_PER_YEAR / len(returns)) - 1


def _ann_vol(returns: pd.Series) -> float:
    returns = returns.dropna()
    if len(returns) < 2:
        return np.nan
    return float(returns.std(ddof=1) * np.sqrt(PERIODS_PER_YEAR))


def _max_drawdown(nav: pd.Series) -> float:
    nav = nav.dropna()
    if nav.empty:
        return np.nan
    return float((nav / nav.cummax() - 1).min())


def _compound(returns: pd.Series) -> pd.Series:
    return (1 + returns.fillna(0)).cumprod()


def _with_datetime_index(obj: pd.DataFrame | pd.Series) -> pd.DataFrame | pd.Series:
    obj = obj.copy()
    obj.index = pd.to_datetime(obj.index)
    return obj.sort_index()


def _factor_benchmark_returns(score: pd.DataFrame, fwd: pd.DataFrame, dates: pd.Index) -> pd.Series:
    common_cols = score.columns.intersection(fwd.columns)
    score = score.reindex(index=dates, columns=common_cols)
    fwd = fwd.reindex(index=dates, columns=common_cols)
    values = []
    counts = []
    for dt in dates:
        s = score.loc[dt]
        r = fwd.loc[dt]
        valid = s.notna() & r.notna()
        values.append(float(r[valid].mean()) if valid.any() else np.nan)
        counts.append(int(valid.sum()))
    return pd.Series(values, index=dates, name="benchmark_return"), pd.Series(counts, index=dates, name="valid_count")


def _load_factor(name: str) -> dict:
    fdir = FACTOR_DIR / name
    quick = json.loads((fdir / "factor_quick_check.json").read_text())
    ic = _with_datetime_index(pd.read_parquet(fdir / "ic_10d.parquet"))
    group_ret = _with_datetime_index(pd.read_parquet(fdir / "groups_10d_group_returns.parquet"))
    group_nav = _with_datetime_index(pd.read_parquet(fdir / "groups_10d_group_navs.parquet"))
    ls_ret = _with_datetime_index(
        pd.read_parquet(fdir / "groups_10d_long_short_returns.parquet").iloc[:, 0]
    )
    score = _with_datetime_index(pd.read_parquet(fdir / "score.parquet"))
    fwd = _with_datetime_index(pd.read_parquet(fdir / "forward_returns_10d.parquet"))

    group_ret.columns = [int(c) for c in group_ret.columns]
    group_nav.columns = [int(c) for c in group_nav.columns]
    top_col = max(group_ret.columns)
    bottom_col = min(group_ret.columns)
    dates = group_ret.index

    bench_ret, valid_count = _factor_benchmark_returns(score, fwd, dates)
    long_ret = group_ret[top_col].rename("long_return")
    short_ret = group_ret[bottom_col].rename("short_return")
    excess_ret = (long_ret - bench_ret).rename("long_excess_return")

    long_nav = _compound(long_ret).rename("long_nav")
    benchmark_nav = _compound(bench_ret).rename("benchmark_nav")
    excess_nav = _compound(excess_ret).rename("long_excess_nav")
    ls_nav = _compound(ls_ret).rename("long_short_nav")

    nav_frame = pd.concat(
        [
            long_nav,
            benchmark_nav,
            excess_nav,
            ls_nav,
            (long_nav / long_nav.cummax() - 1).rename("long_drawdown"),
            (excess_nav / excess_nav.cummax() - 1).rename("long_excess_drawdown"),
            (ls_nav / ls_nav.cummax() - 1).rename("long_short_drawdown"),
            valid_count,
        ],
        axis=1,
    )
    nav_frame.to_csv(OUT_DIR / f"{name}_nav_drawdown.csv", index_label="date")

    group_total = group_nav.iloc[-1].rename("final_nav").to_frame()
    group_total["cum_return"] = group_total["final_nav"] - 1
    group_total["annualized_return"] = [
        _ann_return(group_ret[col]) for col in group_ret.columns
    ]
    group_total.index = [f"G{i + 1}" for i in range(len(group_total))]
    group_total.to_csv(OUT_DIR / f"{name}_group_returns.csv", index_label="group")

    ic_series = ic.iloc[:, 0].dropna()
    ls_ann = _ann_return(ls_ret)
    ls_period_vol = float(ls_ret.dropna().std(ddof=1))
    long_ann = _ann_return(long_ret)
    bench_ann = _ann_return(bench_ret)
    excess_ann = _ann_return(excess_ret)
    row = {
        "factor": name,
        "name_cn": quick["metadata"].get("factor_name", name),
        "date_start": str(dates.min().date()),
        "date_end": str(dates.max().date()),
        "rebalance_count": int(len(dates)),
        "n_groups": int(quick["params"].get("n_groups", len(group_ret.columns))),
        "entry_lag": int(quick["params"].get("entry_lag", 1)),
        "horizon_days": HORIZON_DAYS,
        "coverage": float(quick["summary"].get("coverage", np.nan)),
        "valid_count_mean": float(valid_count.mean()),
        "ic_mean": float(ic_series.mean()),
        "ic_positive_ratio": float((ic_series > 0).mean()),
        "icir_ann": float(ic_series.mean() / ic_series.std(ddof=1) * np.sqrt(PERIODS_PER_YEAR)),
        "long_total_return": float(long_nav.iloc[-1] - 1),
        "long_ann_return": long_ann,
        "long_max_drawdown": _max_drawdown(long_nav),
        "benchmark_ann_return": bench_ann,
        "long_excess_total_return": float(excess_nav.iloc[-1] - 1),
        "long_excess_ann_return": excess_ann,
        "long_excess_max_drawdown": _max_drawdown(excess_nav),
        "long_short_total_return": float(ls_nav.iloc[-1] - 1),
        "long_short_ann_return": ls_ann,
        "long_short_sharpe": (
            float(ls_ret.dropna().mean() / ls_period_vol * np.sqrt(PERIODS_PER_YEAR))
            if ls_period_vol and not np.isnan(ls_period_vol)
            else np.nan
        ),
        "long_short_max_drawdown": _max_drawdown(ls_nav),
        "group1_final_nav": float(group_nav[bottom_col].iloc[-1]),
        "group20_final_nav": float(group_nav[top_col].iloc[-1]),
        "group_monotonicity": float(quick["statistics"]["monotonicity"]["10d"]),
        "gate": "HARD_SUSPECT" if quick["checks"].get("has_hard_suspect") else "OK",
    }

    return {
        "name": name,
        "row": row,
        "nav_frame": nav_frame,
        "group_total": group_total,
    }


def _plot_nav_and_drawdown(name: str, nav: pd.DataFrame) -> None:
    fig, axes = plt.subplots(
        2,
        1,
        figsize=(12, 7),
        sharex=True,
        gridspec_kw={"height_ratios": [2.1, 1]},
    )
    ax = axes[0]
    ax.plot(nav.index, nav["long_nav"], label="Long G20 NAV", linewidth=1.8)
    ax.plot(nav.index, nav["benchmark_nav"], label="Equal-weight benchmark NAV", linewidth=1.3)
    ax.plot(nav.index, nav["long_excess_nav"], label="Long excess NAV", linewidth=1.8)
    ax.set_title(f"{name}: long / benchmark / excess NAV")
    ax.set_ylabel("NAV")
    ax.grid(alpha=0.25)
    ax.legend(loc="upper left")

    dd_ax = axes[1]
    dd_ax.fill_between(nav.index, nav["long_drawdown"], 0, alpha=0.25, label="Long drawdown")
    dd_ax.plot(nav.index, nav["long_excess_drawdown"], label="Excess drawdown", linewidth=1.4)
    dd_ax.set_ylabel("Drawdown")
    dd_ax.grid(alpha=0.25)
    dd_ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(OUT_DIR / f"{name}_long_excess_drawdown.png", dpi=160)
    plt.close(fig)


def _plot_group_bar(name: str, group_total: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(11, 4.6))
    x = np.arange(len(group_total))
    colors = plt.cm.viridis(np.linspace(0.15, 0.85, len(group_total)))
    ax.bar(x, group_total["cum_return"], color=colors)
    ax.set_title(f"{name}: 20-group cumulative return")
    ax.set_ylabel("Cumulative return")
    ax.set_xticks(x)
    ax.set_xticklabels(group_total.index, rotation=0)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT_DIR / f"{name}_group_return_bar.png", dpi=160)
    plt.close(fig)


def _write_summary(summary: pd.DataFrame) -> None:
    summary.to_csv(OUT_DIR / "ms_factor_summary.csv", index=False)
    pct_cols = [
        "coverage",
        "ic_mean",
        "ic_positive_ratio",
        "long_total_return",
        "long_ann_return",
        "long_max_drawdown",
        "benchmark_ann_return",
        "long_excess_total_return",
        "long_excess_ann_return",
        "long_excess_max_drawdown",
        "long_short_total_return",
        "long_short_ann_return",
        "long_short_max_drawdown",
    ]
    md = summary.copy()
    for col in pct_cols:
        md[col] = md[col].map(lambda x: "" if pd.isna(x) else f"{x:.2%}")
    for col in ["icir_ann", "long_short_sharpe", "group_monotonicity"]:
        md[col] = md[col].map(lambda x: "" if pd.isna(x) else f"{x:.2f}")
    for col in ["valid_count_mean", "group1_final_nav", "group20_final_nav"]:
        md[col] = md[col].map(lambda x: "" if pd.isna(x) else f"{x:.2f}")
    selected = [
        "factor",
        "name_cn",
        "date_start",
        "date_end",
        "rebalance_count",
        "coverage",
        "valid_count_mean",
        "ic_mean",
        "icir_ann",
        "ic_positive_ratio",
        "long_ann_return",
        "long_max_drawdown",
        "benchmark_ann_return",
        "long_excess_ann_return",
        "long_excess_max_drawdown",
        "long_short_ann_return",
        "long_short_max_drawdown",
        "group_monotonicity",
        "group1_final_nav",
        "group20_final_nav",
        "gate",
    ]
    text = "# MS Factor Analysis Summary\n\n"
    text += (
        "Scope: h=10 trading days, entry_lag=1, 20 groups. "
        "Long is group 20; benchmark is the equal-weight return of valid scored stocks; "
        "excess return is long minus benchmark per rebalance period.\n\n"
    )
    text += md[selected].to_markdown(index=False)
    text += "\n"
    (OUT_DIR / "MS_FACTOR_ANALYSIS.md").write_text(text)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    results = [_load_factor(name) for name in FACTORS]
    for result in results:
        _plot_nav_and_drawdown(result["name"], result["nav_frame"])
        _plot_group_bar(result["name"], result["group_total"])
    summary = pd.DataFrame([result["row"] for result in results])
    _write_summary(summary)
    print(summary.to_string(index=False))
    print(f"\nWrote analysis artifacts to: {OUT_DIR}")


if __name__ == "__main__":
    main()
