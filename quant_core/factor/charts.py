"""Charts for standardized factor score backtest outputs.

This module consumes the parquet/json files written by
``quant_core.factor.backtest.run_score_backtest`` and renders png charts under
``<backtest_dir>/charts``.  It intentionally has no dependency on agent skill
scripts, so score backtest rendering can be reused by CLI, skill, and future Web
jobs through the same core entry.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd


def render_score_backtest_charts(
    backtest_dir: str | Path,
    charts_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Render standard score-backtest charts into ``charts_dir``.

    Args:
        backtest_dir: Directory containing standard parquet outputs, such as
            ``long_nav.parquet`` and ``ic_series.parquet``.
        charts_dir: Optional output directory. Defaults to ``backtest_dir/charts``.

    Returns:
        Mapping from chart key to png path. Missing source data is skipped.
    """

    _setup_font()
    root = Path(backtest_dir)
    out_dir = Path(charts_dir) if charts_dir is not None else root / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    long_nav = _read_frame(root / "long_nav.parquet")
    if long_nav is not None and len(long_nav) >= 2:
        path = out_dir / "long_nav.png"
        _plot_long_nav(long_nav, path)
        out["long_nav"] = path

        if "short_nav" in long_nav:
            path = out_dir / "short_nav.png"
            _plot_series(long_nav[["short_nav"]], path, title="空头净值", ylabel="净值")
            out["short_nav"] = path

        cols = [c for c in ("long_nav", "benchmark_nav", "long_relative_nav") if c in long_nav.columns]
        if cols:
            path = out_dir / "long_benchmark_excess_nav.png"
            _plot_series(long_nav[cols], path, title="多头 / 基准 / 相对净值", ylabel="净值")
            out["long_benchmark_excess_nav"] = path

        if "long_short_nav" in long_nav:
            path = out_dir / "long_short_nav.png"
            cols = [c for c in ("long_nav", "short_nav", "long_short_nav") if c in long_nav.columns]
            _plot_series(
                long_nav[cols].dropna(how="all"),
                path,
                title="多头 / 空头 / 多空净值",
                ylabel="净值",
            )
            out["long_short_nav"] = path

        path = out_dir / "annual_heatmap.png"
        if _plot_monthly_heatmap(long_nav.get("long_nav", pd.Series(dtype=float)), path):
            out["annual_heatmap"] = path

    group_nav = _read_frame(root / "group_nav.parquet")
    if group_nav is not None and len(group_nav) >= 2:
        path = out_dir / "groups_nav.png"
        _plot_group_nav(group_nav, path)
        out["groups_nav"] = path

        path = out_dir / "group_return_bar.png"
        _plot_group_return_bar(group_nav, path, title="分组累计收益")
        out["group_return_bar"] = path

        path = out_dir / "groups_cum.png"
        _plot_group_return_bar(group_nav, path, title="分组累计收益")
        out["groups_cum"] = path

    start_offset = _read_frame(root / "start_offset_long_nav.parquet")
    if start_offset is not None and len(start_offset) >= 2:
        cols = [c for c in start_offset.columns if str(c).endswith("_long_nav")]
        if cols:
            path = out_dir / "start_offset_long_nav.png"
            _plot_series(start_offset[cols], path, title="不同调仓起点多头净值", ylabel="净值")
            out["start_offset_long_nav"] = path

    cumulative_ic = _read_frame(root / "cumulative_ic.parquet")
    if cumulative_ic is not None and len(cumulative_ic) >= 2:
        path = out_dir / "cumulative_ic.png"
        _plot_series(cumulative_ic, path, title="累计 IC", ylabel="累计 IC", hline=0.0)
        out["cumulative_ic"] = path

    coverage = _read_frame(root / "coverage.parquet")
    if coverage is not None and len(coverage) >= 2:
        path = out_dir / "coverage_series.png"
        _plot_series(coverage, path, title="因子覆盖率", ylabel="覆盖率", ylim=(0.0, 1.05))
        out["coverage_series"] = path

    drawdown = _read_frame(root / "drawdown.parquet")
    if drawdown is not None and len(drawdown) >= 2:
        path = out_dir / "drawdown.png"
        _plot_series(drawdown, path, title="回撤", ylabel="回撤", hline=0.0)
        out["drawdown"] = path

    summary_by_year = _read_frame(root / "summary_by_year.parquet")
    if summary_by_year is not None and not summary_by_year.empty:
        path = out_dir / "summary_by_year.png"
        _plot_year_summary(summary_by_year, path)
        out["summary_by_year"] = path

        path = out_dir / "annual_table_actual.png"
        _plot_year_summary(summary_by_year, path)
        out["annual_table_actual"] = path

        path = out_dir / "annual_table_diff.png"
        if _plot_year_relative(summary_by_year, path):
            out["annual_table_diff"] = path

    barra = _read_frame(root / "barra_correlation.parquet")
    if barra is not None and not barra.dropna(how="all").empty:
        path = out_dir / "barra_correlation.png"
        _plot_mean_barra(barra, path)
        out["barra_correlation"] = path

    autocorr = _read_frame(root / "autocorrelation.parquet")
    if autocorr is not None and not autocorr.dropna(how="all").empty:
        path = out_dir / "autocorrelation.png"
        _plot_mean_barra(autocorr, path, title="因子自相关")
        out["autocorrelation"] = path

    score = _read_frame(root / "score.parquet")
    if score is not None and not score.dropna(how="all").empty:
        path = out_dir / "factor_distribution.png"
        _plot_factor_distribution(score, path)
        out["factor_distribution"] = path

    params = _read_json(root / "params.json")
    if coverage is not None and not coverage.empty:
        path = out_dir / "funnel.png"
        _plot_funnel(coverage, score, params, path)
        out["funnel"] = path

    return out


def _setup_font() -> None:
    names = {font.name for font in fm.fontManager.ttflist}
    for name in ("Heiti SC", "PingFang SC", "STHeiti", "SimHei", "WenQuanYi Micro Hei"):
        if name in names:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams["axes.unicode_minus"] = False


def _read_frame(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    if not isinstance(frame.index, pd.DatetimeIndex):
        try:
            frame.index = pd.to_datetime(frame.index)
        except Exception:
            pass
    return frame.sort_index()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _mean_col(frame: pd.DataFrame, name: str) -> float:
    if name in frame:
        return float(frame[name].dropna().mean())
    if frame.shape[1]:
        return float(frame.iloc[:, 0].dropna().mean())
    return float("nan")


def _plot_series(
    frame: pd.DataFrame,
    path: Path,
    *,
    title: str,
    ylabel: str,
    hline: float | None = None,
    ylim: tuple[float, float] | None = None,
) -> None:
    frame = frame.dropna(how="all")
    fig, ax = plt.subplots(figsize=(10.8, 5.0))
    for col in frame.columns:
        s = frame[col].dropna()
        if len(s):
            ax.plot(s.index, s.values, linewidth=1.5, label=_label(col))
    if hline is not None:
        ax.axhline(hline, color="#666666", linewidth=0.8, alpha=0.6)
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.set_title(title, loc="left", fontsize=13)
    ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.2)
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="best", fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_long_nav(nav: pd.DataFrame, path: Path) -> None:
    cols = [
        col
        for col in ("long_nav", "benchmark_nav", "long_relative_nav", "long_short_nav")
        if col in nav.columns
    ]
    _plot_series(nav[cols], path, title="多头净值", ylabel="净值")


def _plot_group_nav(nav: pd.DataFrame, path: Path) -> None:
    frame = nav.copy()
    frame.columns = [f"G{i + 1}" for i in range(len(frame.columns))]
    fig, ax = plt.subplots(figsize=(11.5, 5.4))
    colors = plt.cm.RdYlGn(np.linspace(0.08, 0.92, len(frame.columns)))
    for color, col in zip(colors, frame.columns, strict=False):
        ax.plot(frame.index, frame[col], linewidth=1.2, color=color, label=col)
    ax.set_title("分组净值", loc="left", fontsize=13)
    ax.set_ylabel("净值")
    ax.grid(True, alpha=0.2)
    ax.legend(ncol=min(5, len(frame.columns)), fontsize=8)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_group_return_bar(nav: pd.DataFrame, path: Path, *, title: str) -> None:
    returns = nav.apply(_total_return)
    labels = [f"G{i + 1}" for i in range(len(returns))]
    colors = plt.cm.RdYlGn(np.linspace(0.08, 0.92, len(returns)))
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.bar(labels, returns.values, color=colors)
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_title(title, loc="left", fontsize=13)
    ax.set_ylabel("累计收益")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_year_relative(frame: pd.DataFrame, path: Path) -> bool:
    if "year" in frame.columns:
        plot = frame.set_index("year")
    else:
        plot = frame.copy()
    cols = [c for c in ("long_relative_return", "relative_max_drawdown", "ic") if c in plot]
    if not cols:
        return False
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    plot[cols].plot(kind="bar", ax=ax, width=0.78)
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_title("分年相对表现", loc="left", fontsize=13)
    ax.set_xlabel("")
    ax.set_ylabel("相对收益 / 回撤 / IC")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:.0%}" if abs(x) <= 1.5 else f"{x:.2f}"))
    ax.grid(axis="y", alpha=0.2)
    ax.legend([_label(c) for c in cols], fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_monthly_heatmap(nav: pd.Series, path: Path) -> bool:
    s = nav.dropna().astype(float)
    if len(s) < 2:
        return False
    monthly = s.resample("ME").last().pct_change(fill_method=None).dropna()
    if monthly.empty:
        return False
    table = monthly.to_frame("ret")
    table["year"] = table.index.year
    table["month"] = table.index.month
    pivot = table.pivot(index="year", columns="month", values="ret").sort_index()
    fig, ax = plt.subplots(figsize=(10.5, max(2.8, 0.36 * len(pivot) + 1.8)))
    im = ax.imshow(pivot.values, aspect="auto", cmap="RdYlGn", vmin=-0.15, vmax=0.15)
    ax.set_title("月度收益热力", loc="left", fontsize=13)
    ax.set_xticks(range(12))
    ax.set_xticklabels([str(i) for i in range(1, 13)])
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels([str(x) for x in pivot.index])
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            value = pivot.iloc[i, j]
            if pd.notna(value):
                ax.text(j, i, f"{value:.1%}", ha="center", va="center", fontsize=7)
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02, format=mticker.PercentFormatter(1.0))
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_factor_distribution(score: pd.DataFrame, path: Path) -> None:
    values = score.to_numpy(dtype=float).ravel()
    values = values[np.isfinite(values)]
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.hist(values, bins=50, color="#4c78a8", alpha=0.82)
    ax.set_title("因子值分布", loc="left", fontsize=13)
    ax.set_xlabel("score")
    ax.set_ylabel("频数")
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_funnel(
    coverage: pd.DataFrame,
    score: pd.DataFrame | None,
    params: dict[str, Any],
    path: Path,
) -> None:
    target_cov = _mean_col(coverage, "target_coverage")
    score_cov = _mean_col(coverage, "score_coverage")
    if score is not None:
        valid_count = float(score.notna().sum(axis=1).mean())
    else:
        valid_count = float("nan")
    n_groups = params.get("n_groups")
    labels = ["score覆盖率", "目标池覆盖率", "平均有效股票", "分组数"]
    values = [
        score_cov if np.isfinite(score_cov) else target_cov,
        target_cov,
        valid_count,
        float(n_groups) if n_groups not in (None, "") else float("nan"),
    ]
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    colors = ["#4c78a8", "#59a14f", "#f28e2b", "#b07aa1"]
    ax.bar(labels, [0.0 if not np.isfinite(v) else v for v in values], color=colors)
    ax.set_title("选股漏斗", loc="left", fontsize=13)
    ax.grid(axis="y", alpha=0.2)
    for idx, value in enumerate(values):
        text = "-" if not np.isfinite(value) else (f"{value:.1%}" if idx < 2 else f"{value:.0f}")
        ax.text(idx, 0.0 if not np.isfinite(value) else value, text, ha="center", va="bottom", fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_year_summary(frame: pd.DataFrame, path: Path) -> None:
    if "year" in frame.columns:
        plot = frame.set_index("year")
    else:
        plot = frame.copy()
    cols = [c for c in ("long_cumulative_return", "long_relative_return", "max_drawdown") if c in plot]
    if not cols:
        return
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    plot[cols].plot(kind="bar", ax=ax, width=0.78)
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_title("分年统计", loc="left", fontsize=13)
    ax.set_xlabel("")
    ax.set_ylabel("收益 / 回撤")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.grid(axis="y", alpha=0.2)
    ax.legend([_label(c) for c in cols], fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _plot_mean_barra(frame: pd.DataFrame, path: Path, *, title: str = "Barra 相关性") -> None:
    means = frame.mean(skipna=True).dropna()
    if means.empty:
        return
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    colors = ["#d62728" if v > 0 else "#1f77b4" for v in means.values]
    ax.bar([str(x) for x in means.index], means.values, color=colors)
    ax.axhline(0, color="#666666", linewidth=0.8)
    ax.set_title(title, loc="left", fontsize=13)
    ax.set_ylabel("均值")
    ax.grid(axis="y", alpha=0.2)
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right")
    fig.tight_layout()
    fig.savefig(path, dpi=140, bbox_inches="tight")
    plt.close(fig)


def _total_return(series: pd.Series) -> float:
    s = series.dropna().astype(float)
    if len(s) < 2 or float(s.iloc[0]) == 0.0:
        return float("nan")
    return float(s.iloc[-1] / s.iloc[0] - 1.0)


def _label(value: Any) -> str:
    mapping = {
        "long_nav": "多头",
        "benchmark_nav": "基准",
        "long_relative_nav": "多头相对",
        "long_short_nav": "多空",
        "short_nav": "空头",
        "long_cumulative_return": "多头累计收益",
        "long_relative_return": "多头相对收益",
        "max_drawdown": "最大回撤",
        "relative_max_drawdown": "相对最大回撤",
        "long_relative_return": "多头相对收益",
        "target_coverage": "目标池覆盖率",
        "score_coverage": "score 覆盖率",
        "ic": "IC",
    }
    return mapping.get(str(value), str(value))


__all__ = ["render_score_backtest_charts"]
