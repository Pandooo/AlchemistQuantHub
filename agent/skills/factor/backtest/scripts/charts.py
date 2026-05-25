"""
agent/skills/factor/backtest/scripts/charts.py

Phase A 因子产物图表渲染. 仅依赖 matplotlib + pandas + numpy.

入口:
    render_factor_charts(round_dir, factor_code) -> dict[name, Path]
    自动扫 round_dir/factors/{factor_code}/ 下 ic.parquet / groups_10.parquet /
    score.parquet / coverage_series.parquet, 生成 charts/*.png 全套.

设计参考 AAQ qlib/report/blocks/{factor,equity,diagnostic,table}.py
(只搬纯绘图函数, 不引 qlib 业务类).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.cm as cm
import matplotlib.colors as mcolors
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd


def _setup_chinese_font() -> None:
    for name in ["Heiti SC", "PingFang SC", "STHeiti", "SimHei", "WenQuanYi Micro Hei"]:
        if name in {f.name for f in fm.fontManager.ttflist}:
            plt.rcParams["font.family"] = name
            plt.rcParams["axes.unicode_minus"] = False
            return


_setup_chinese_font()


def _group_colors(n: int) -> list:
    return [cm.RdYlGn(p) for p in np.linspace(0.05, 0.95, n)]


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 1. 累计 IC ━━━━━━━━━━━━━━━━━━━━━━━━━


def cumulative_ic_chart(ic_series: pd.Series, out_path: Path,
                        title: str = "累计 IC") -> Path:
    fig, ax = plt.subplots(figsize=(16, 4))
    cum_ic = ic_series.cumsum()
    ax.plot(cum_ic.index, cum_ic.values, color="#2980b9", linewidth=1.3, label="累计 IC")
    ax.axhline(0, color="#555", linewidth=0.6)
    mean_ic = ic_series.mean()
    icir = ic_series.mean() / ic_series.std() * np.sqrt(252) if ic_series.std() else 0
    ax.set_title(f"{title}  (mean IC={mean_ic:.4f}, ann ICIR={icir:.2f})",
                 fontsize=10, loc="left")
    ax.grid(True, alpha=0.15)
    ax.tick_params(labelsize=7)
    ax.legend(fontsize=8)
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 2. 分组净值 ━━━━━━━━━━━━━━━━━━━━━━━━━


def groups_nav_chart(equity_by_group: pd.DataFrame, out_path: Path,
                     title: str = "分组净值") -> Path:
    g_cols = list(equity_by_group.columns)
    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(16, 10), gridspec_kw={"height_ratios": [3, 1]}, sharex=True)
    colors = _group_colors(len(g_cols))
    for col, color in zip(g_cols, colors):
        s = equity_by_group[col].dropna()
        if len(s) < 2:
            continue
        ann = (s.iloc[-1] / s.iloc[0]) ** (252 / len(s)) - 1
        ax_top.plot(s.index, s.values, color=color, linewidth=1.2,
                    label=f"G{col} (年化 {ann:.1%})")
    ax_top.axhline(1.0, color="#bbb", linestyle=":", linewidth=0.7)
    ax_top.set_title(title, fontsize=10, loc="left")
    ax_top.set_ylabel("净值", fontsize=9)
    ax_top.legend(fontsize=7, ncol=min(5, len(g_cols)), loc="upper left")
    ax_top.grid(True, alpha=0.15)
    ax_top.tick_params(labelsize=7)
    # 副图: 顶组回撤
    g_top = equity_by_group[g_cols[-1]].dropna()
    if len(g_top):
        dd = (g_top / g_top.cummax() - 1).fillna(0)
        ax_bot.fill_between(dd.index, dd.values, 0, color="#e74c3c", alpha=0.3)
        ax_bot.plot(dd.index, dd.values, color="#e74c3c", linewidth=0.8)
        ax_bot.axhline(0, color="#555", linewidth=0.6)
        ax_bot.set_ylabel(f"G{g_cols[-1]} 回撤", fontsize=9)
        ax_bot.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
        ax_bot.grid(True, alpha=0.12)
        ax_bot.tick_params(labelsize=7)
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 3. 多空净值 + 回撤 ━━━━━━━━━━━━━━━━━━━━━━━━━


def long_short_nav_chart(equity_by_group: pd.DataFrame, out_path: Path,
                         title: str = "多空净值 (G_N - G_1)") -> Path:
    g_cols = list(equity_by_group.columns)
    if len(g_cols) < 2:
        return out_path
    g_lo, g_hi = g_cols[0], g_cols[-1]
    rets_hi = equity_by_group[g_hi].pct_change().fillna(0)
    rets_lo = equity_by_group[g_lo].pct_change().fillna(0)
    ls_ret = rets_hi - rets_lo
    ls_eq = (1 + ls_ret).cumprod()
    fig, ax = plt.subplots(figsize=(16, 6))
    ax.plot(ls_eq.index, ls_eq.values, color="#1a252f", linewidth=1.4,
            label=f"G{g_hi}-G{g_lo} 多空净值")
    ax.axhline(1.0, color="#bbb", linestyle=":", linewidth=0.7)
    dd = (ls_eq / ls_eq.cummax() - 1).fillna(0)
    ax_dd = ax.twinx()
    ax_dd.fill_between(dd.index, dd.values, 0, color="#e74c3c", alpha=0.18)
    ax_dd.set_ylim(bottom=float(dd.min()) * 1.2, top=0)
    ax_dd.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
    ax_dd.tick_params(axis="y", colors="#e74c3c", labelsize=7)
    if len(ls_eq) > 1 and ls_eq.iloc[-1] > 0:
        ann = ls_eq.iloc[-1] ** (252 / len(ls_eq)) - 1
    else:
        ann = 0.0
    mdd = float(dd.min())
    ax.set_title(f"{title}  (年化 {ann:.2%}, MDD {mdd:.2%})", fontsize=10, loc="left")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.15)
    ax.tick_params(labelsize=7)
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


def low_frequency_nav_chart(nav: pd.DataFrame, drawdown: pd.DataFrame, out_path: Path,
                            title: str = "多头 / 基准 / 超额净值") -> Path:
    if nav.empty:
        return out_path
    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(16, 8), gridspec_kw={"height_ratios": [3, 1]}, sharex=True
    )
    for col, label, color in (
        ("long_nav", "多头", "#1f77b4"),
        ("benchmark_nav", "等权基准", "#7f8c8d"),
        ("long_excess_nav", "多头超额", "#c0392b"),
    ):
        if col in nav:
            ax_top.plot(nav.index, nav[col], linewidth=1.2, label=label, color=color)
    ax_top.axhline(1.0, color="#bbb", linestyle=":", linewidth=0.7)
    ax_top.set_title(title, fontsize=10, loc="left")
    ax_top.set_ylabel("净值", fontsize=9)
    ax_top.legend(fontsize=8)
    ax_top.grid(True, alpha=0.15)
    ax_top.tick_params(labelsize=7)
    dd_col = "long_excess_drawdown" if "long_excess_drawdown" in drawdown else None
    if dd_col:
        dd = drawdown[dd_col].fillna(0)
        ax_bot.fill_between(dd.index, dd.values, 0, color="#c0392b", alpha=0.25)
        ax_bot.plot(dd.index, dd.values, color="#c0392b", linewidth=0.8)
        ax_bot.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
        ax_bot.set_ylabel("超额回撤", fontsize=9)
        ax_bot.grid(True, alpha=0.12)
        ax_bot.tick_params(labelsize=7)
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


def group_return_bar_chart(summary: pd.DataFrame, out_path: Path,
                           title: str = "分组累计收益") -> Path:
    if summary.empty or "cumulative_return" not in summary:
        return out_path
    labels = summary["group"].astype(str).tolist() if "group" in summary else [str(i + 1) for i in range(len(summary))]
    values = summary["cumulative_return"].astype(float).to_numpy()
    colors = _group_colors(len(values))
    fig, ax = plt.subplots(figsize=(14, 4))
    ax.bar(labels, values, color=colors, edgecolor="#333", linewidth=0.3)
    ax.axhline(0, color="#555", linewidth=0.7)
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
    ax.set_title(title, fontsize=10, loc="left")
    ax.grid(axis="y", alpha=0.15)
    ax.tick_params(labelsize=7)
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 4. 年度月度热力 ━━━━━━━━━━━━━━━━━━━━━━━━━


def annual_heatmap_chart(equity_by_group: pd.DataFrame, out_path: Path,
                         group: int | None = None,
                         title: str = "顶组月度收益") -> Path:
    g_cols = list(equity_by_group.columns)
    if not g_cols:
        return out_path
    g = g_cols[-1] if group is None else group
    nav = equity_by_group[g].dropna()
    if len(nav) < 2:
        return out_path
    rets = nav.pct_change().fillna(0)
    rets.index = pd.to_datetime(rets.index)
    df = rets.to_frame("ret")
    df["year"] = df.index.year
    df["month"] = df.index.month
    monthly = df.groupby(["year", "month"])["ret"].sum().unstack(fill_value=np.nan)
    fig, ax = plt.subplots(figsize=(14, max(4, len(monthly) * 0.25 + 1)))
    vmax = float(np.nanmax(np.abs(monthly.values))) or 0.01
    norm = mcolors.TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax)
    im = ax.imshow(monthly.values, cmap="RdYlGn", norm=norm, aspect="auto")
    ax.set_xticks(range(len(monthly.columns)))
    ax.set_xticklabels([f"{m}月" for m in monthly.columns], fontsize=8)
    ax.set_yticks(range(len(monthly.index)))
    ax.set_yticklabels(monthly.index, fontsize=8)
    for i in range(len(monthly)):
        for j in range(len(monthly.columns)):
            v = monthly.values[i, j]
            if not np.isnan(v):
                ax.text(j, i, f"{v*100:.1f}", ha="center", va="center", fontsize=6,
                        color="white" if abs(v) > vmax * 0.5 else "black")
    ax.set_title(f"{title} (G{g}, %)", fontsize=10, loc="left")
    fig.colorbar(im, ax=ax, format=mticker.PercentFormatter(1.0, decimals=1))
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 5. 因子分布 ━━━━━━━━━━━━━━━━━━━━━━━━━


def factor_distribution_chart(score: pd.DataFrame, out_path: Path,
                              title: str = "因子分布") -> Path:
    """上: 末截面 hist (99% clip); 下: 时序 mean/std/skew."""
    if score.empty:
        return out_path
    fig, (ax_h, ax_t) = plt.subplots(2, 1, figsize=(14, 7), gridspec_kw={"height_ratios": [2, 1]})
    # 末截面分布
    last = score.iloc[-1].dropna()
    if len(last):
        lo, hi = last.quantile(0.005), last.quantile(0.995)
        clipped = last.clip(lo, hi)
        ax_h.hist(clipped, bins=50, color="#3498db", alpha=0.75, edgecolor="#222")
        ax_h.axvline(clipped.mean(), color="#e74c3c", linestyle="--", linewidth=1,
                     label=f"mean={clipped.mean():.4f}")
        ax_h.set_title(f"{title} — 末截面 {score.index[-1]} (99% clip, n={len(last)})",
                       fontsize=10, loc="left")
        ax_h.legend(fontsize=8)
        ax_h.grid(True, alpha=0.15)
        ax_h.tick_params(labelsize=7)
    # 时序 stat
    mean_ts = score.mean(axis=1)
    std_ts = score.std(axis=1)
    ax_t.plot(mean_ts.index, mean_ts.values, color="#2980b9", linewidth=1, label="cross-sec mean")
    ax_t.plot(std_ts.index, std_ts.values, color="#e67e22", linewidth=1, label="cross-sec std")
    ax_t.axhline(0, color="#555", linewidth=0.5)
    ax_t.set_title("横截面 mean / std 时序", fontsize=9, loc="left")
    ax_t.legend(fontsize=7)
    ax_t.grid(True, alpha=0.12)
    ax_t.tick_params(labelsize=7)
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 6. universe 覆盖率 ━━━━━━━━━━━━━━━━━━━━━━━━━


def coverage_series_chart(coverage: pd.Series, out_path: Path,
                          title: str = "Universe 覆盖率") -> Path:
    if coverage.empty:
        return out_path
    fig, ax = plt.subplots(figsize=(16, 4))
    ax.fill_between(coverage.index, coverage.values, 0, color="#27ae60", alpha=0.25)
    ax.plot(coverage.index, coverage.values, color="#27ae60", linewidth=1)
    ax.axhline(0.6, color="#e74c3c", linestyle="--", linewidth=0.7, label="60% 阈值")
    ax.set_ylim(0, 1.05)
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
    ax.set_title(f"{title} (mean={coverage.mean():.1%})", fontsize=10, loc="left")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.15)
    ax.tick_params(labelsize=7)
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 入口 ━━━━━━━━━━━━━━━━━━━━━━━━━


def render_factor_charts(round_dir: str | Path, factor_code: str) -> dict[str, Path]:
    """扫 round_dir/factors/{factor_code}/ 下产物, 落图到 charts/.

    Returns {chart_name: Path}; 缺失数据的图静默跳过.
    """
    round_dir = Path(round_dir)
    f_dir = round_dir / "factors" / factor_code
    out_dir = f_dir / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    # 1. 累计 IC — 优先 ic_{h}d.parquet (单 horizon 一文件), 兼容老 ic.parquet (长表)
    ic_series = None
    # 新命名: ic_21d.parquet / ic_20d.parquet (column = ic_{h}d 单列)
    for h in (10, 21, 20, 63, 5, 126):
        ic_pq = f_dir / f"ic_{h}d.parquet"
        if ic_pq.exists():
            ic_df = pd.read_parquet(ic_pq)
            if len(ic_df) >= 5:
                ic_series = ic_df.iloc[:, 0]
                ic_series.index = pd.to_datetime(ic_series.index)
                break
    # 老命名兼容
    if ic_series is None:
        ic_pq = f_dir / "ic.parquet"
        if ic_pq.exists():
            ic_long = pd.read_parquet(ic_pq)
            if "horizon" in ic_long.columns and "ic" in ic_long.columns:
                ic_20 = ic_long[ic_long["horizon"] == 20].set_index("date")["ic"]
                ic_20.index = pd.to_datetime(ic_20.index)
                if len(ic_20) >= 5:
                    ic_series = ic_20
    if ic_series is not None and len(ic_series.dropna()) >= 5:
        out["cumulative_ic"] = cumulative_ic_chart(
            ic_series, out_dir / "cumulative_ic.png")

    # 2-4. groups — 优先 groups_{h}d_group_navs.parquet (group_navs DataFrame),
    #      兼容老 groups_10.parquet
    groups_df = None
    for h in (10, 21, 20, 63, 5, 126):
        groups_pq = f_dir / f"groups_{h}d_group_navs.parquet"
        if groups_pq.exists():
            groups_df = pd.read_parquet(groups_pq)
            break
    if groups_df is None:
        groups_pq = f_dir / "groups_10.parquet"
        if groups_pq.exists():
            groups_df = pd.read_parquet(groups_pq)
    if groups_df is not None and len(groups_df) >= 2:
        groups_df.index = pd.to_datetime(groups_df.index)
        out["groups_nav"] = groups_nav_chart(
            groups_df, out_dir / "groups_nav.png")
        out["long_short_nav"] = long_short_nav_chart(
            groups_df, out_dir / "long_short_nav.png")
        out["annual_heatmap"] = annual_heatmap_chart(
            groups_df, out_dir / "annual_heatmap.png")

    low_nav = None
    low_drawdown = None
    low_summary = None
    for h in (10, 21, 20, 63, 5, 126):
        nav_pq = f_dir / f"low_frequency_nav_{h}d.parquet"
        dd_pq = f_dir / f"low_frequency_drawdown_{h}d.parquet"
        summary_csv = f_dir / f"low_frequency_group_summary_{h}d.csv"
        if nav_pq.exists() and dd_pq.exists():
            low_nav = pd.read_parquet(nav_pq)
            low_nav.index = pd.to_datetime(low_nav.index)
            low_drawdown = pd.read_parquet(dd_pq)
            low_drawdown.index = pd.to_datetime(low_drawdown.index)
            if summary_csv.exists():
                low_summary = pd.read_csv(summary_csv)
            break
    if low_nav is not None and low_drawdown is not None and len(low_nav) >= 2:
        out["long_benchmark_excess_nav"] = low_frequency_nav_chart(
            low_nav, low_drawdown, out_dir / "long_benchmark_excess_nav.png")
    if low_summary is not None and len(low_summary):
        out["group_return_bar"] = group_return_bar_chart(
            low_summary, out_dir / "group_return_bar.png")

    # 5. score.parquet
    score_pq = f_dir / "score.parquet"
    if score_pq.exists():
        score_df = pd.read_parquet(score_pq)
        if len(score_df):
            score_df.index = pd.to_datetime(score_df.index)
            out["factor_distribution"] = factor_distribution_chart(
                score_df, out_dir / "factor_distribution.png")

    # 6. coverage_series.parquet
    cov_pq = f_dir / "coverage_series.parquet"
    if cov_pq.exists():
        cov_df = pd.read_parquet(cov_pq)
        if "coverage" in cov_df.columns and len(cov_df):
            cov = cov_df["coverage"]
            cov.index = pd.to_datetime(cov.index)
            out["coverage_series"] = coverage_series_chart(
                cov, out_dir / "coverage_series.png")

    return out


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Render Phase A factor charts")
    parser.add_argument("round_dir", help="rounds/r{N} 目录")
    parser.add_argument("factor_code", help="factor_code (e.g. ANALYST_FORECAST_BIAS)")
    args = parser.parse_args()
    out = render_factor_charts(args.round_dir, args.factor_code)
    print(f"生成 {len(out)} 图:")
    for name, p in out.items():
        print(f"  {name}: {p}")
