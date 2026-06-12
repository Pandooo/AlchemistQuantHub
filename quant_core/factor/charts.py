"""Charts for standardized factor score backtest outputs.

This module consumes the parquet/json files written by
``quant_core.factor.backtest.run_score_backtest`` and renders PNG charts under
``<backtest_dir>/charts``.  It intentionally has no dependency on agent skill
scripts, so score backtest rendering can be reused by CLI, skill, and future Web
jobs through the same core entry.
"""

# ruff: noqa: E402,I001
from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.cm as cm
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd


BLUE = "#1f77b4"
RED = "#e31a1c"
GRAY = "#6f6f6f"
LIGHT_GRID = "#d9d9d9"
GREEN = "#2ca25f"
PURPLE = "#7b3294"

DEPRECATED_CHART_FILES = {
    "ic_cum_ic.png",
    "long_excess_drawdown.png",
    "long_benchmark_excess_nav.png",
    "group_nav_bar.png",
    "groups_cum.png",
    "group_return_bar.png",
    "coverage.png",
    "coverage_series.png",
    "summary_by_year.png",
}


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

    _setup_plot_style()
    root = Path(backtest_dir)
    out_dir = Path(charts_dir) if charts_dir is not None else root / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    _remove_deprecated_charts(out_dir)
    out: dict[str, Path] = {}

    params = _read_json(root / "params.json")
    title_prefix = _title_prefix(root, params)
    rebalance_period = _int_or_none(params.get("rebalance_period"))
    if rebalance_period is None and params.get("rebalance_mode") == "month_end":
        rebalance_period = 21  # 月末调仓: 月均交易日 (ICIR 年化折算与 ic_21d 列对齐)
    n_groups = _int_or_none(params.get("n_groups"))

    long_nav = _read_frame(root / "long_nav.parquet")
    drawdown = _read_frame(root / "drawdown.parquet")
    if long_nav is not None and len(long_nav.dropna(how="all")) >= 2:
        path = out_dir / "long_nav.png"
        _plot_long_excess_drawdown(
            long_nav,
            drawdown,
            path,
            title=_nav_title(title_prefix, rebalance_period, n_groups),
        )
        out["long_nav"] = path

        if "short_nav" in long_nav:
            path = out_dir / "short_nav.png"
            if _plot_single_nav_drawdown(
                long_nav,
                drawdown,
                path,
                title=f"{title_prefix} Short NAV",
                nav_col="short_nav",
                label="Short NAV",
                color=PURPLE,
            ):
                out["short_nav"] = path

        if "long_short_nav" in long_nav:
            path = out_dir / "long_short_nav.png"
            cols = [c for c in ("long_nav", "short_nav", "long_short_nav") if c in long_nav.columns]
            _plot_long_short_nav(
                long_nav[cols].dropna(how="all"),
                path,
                title=f"{title_prefix} Long / Short / Long-Short NAV",
            )
            out["long_short_nav"] = path

        path = out_dir / "annual_heatmap.png"
        if _plot_monthly_heatmap(long_nav.get("long_nav", pd.Series(dtype=float)), path, title_prefix):
            out["annual_heatmap"] = path

    group_nav = _read_frame(root / "group_nav.parquet")
    if group_nav is not None and len(group_nav.dropna(how="all")) >= 2:
        group_nav = _as_group_frame(group_nav)
        path = out_dir / "groups_nav.png"
        _plot_groups_nav(group_nav, path, title_prefix)
        out["groups_nav"] = path

    start_offset = _read_frame(root / "start_offset_long_nav.parquet")
    if start_offset is not None and len(start_offset.dropna(how="all")) >= 2:
        cols = [c for c in start_offset.columns if str(c).endswith("_long_nav")]
        if cols:
            path = out_dir / "start_offset_long_nav.png"
            _plot_nav_lines(
                start_offset[cols],
                path,
                title=f"{title_prefix} Staggered Start NAV",
                ylabel="NAV",
                colors=_line_palette(len(cols), cmap_name="viridis"),
            )
            out["start_offset_long_nav"] = path

    ic_series = _read_frame(root / "ic_series.parquet")
    cumulative_ic = _read_frame(root / "cumulative_ic.parquet")
    if ic_series is not None and len(ic_series.dropna(how="all")) >= 2:
        path = out_dir / "cumulative_ic.png"
        _plot_ic_cumulative_ic(
            ic_series,
            cumulative_ic,
            path,
            title=f"{title_prefix} IC and Cumulative IC",
            rebalance_period=rebalance_period,
        )
        out["cumulative_ic"] = path
    elif cumulative_ic is not None and len(cumulative_ic) >= 2:
        path = out_dir / "cumulative_ic.png"
        _plot_nav_lines(
            cumulative_ic,
            path,
            title=f"{title_prefix} Cumulative IC",
            ylabel="Cum IC",
            colors=[RED, GRAY, BLUE],
            hline=0.0,
        )
        out["cumulative_ic"] = path

    coverage = _read_frame(root / "coverage.parquet")

    coverage_series = _read_frame(root / "coverage_series.parquet")
    if long_nav is not None and len(long_nav.dropna(how="all")) >= 2:
        path = out_dir / "period_stats_table.png"
        if _plot_period_stats_table(
            long_nav,
            ic_series,
            coverage_series,
            path,
            title=f"{title_prefix} Period Stats (Full + Yearly)",
            rebalance_period=rebalance_period,
        ):
            out["period_stats_table"] = path

    summary_by_year = _read_frame(root / "summary_by_year.parquet")
    if summary_by_year is not None and not summary_by_year.empty:
        path = out_dir / "annual_table_actual.png"
        if _plot_year_summary(summary_by_year, path, title=f"{title_prefix} Yearly Summary"):
            out["annual_table_actual"] = path

        path = out_dir / "annual_table_diff.png"
        if _plot_year_relative(summary_by_year, path, title=f"{title_prefix} Yearly Relative Metrics"):
            out["annual_table_diff"] = path

    barra = _read_frame(root / "barra_correlation.parquet")
    if barra is not None and not barra.dropna(how="all").empty:
        path = out_dir / "barra_correlation.png"
        _plot_mean_bar(barra, path, title=f"{title_prefix} Barra Correlation")
        out["barra_correlation"] = path

    autocorr = _read_frame(root / "autocorrelation.parquet")
    if autocorr is not None and not autocorr.dropna(how="all").empty:
        path = out_dir / "autocorrelation.png"
        if _plot_autocorrelation_series(autocorr, path, title=f"{title_prefix} Factor Autocorrelation"):
            out["autocorrelation"] = path

    score = _read_frame(root / "processed_score.parquet")
    if score is None:
        score = _read_frame(root / "score.parquet")
    if score is not None and not score.dropna(how="all").empty:
        path = out_dir / "factor_distribution.png"
        _plot_factor_distribution(score, path, title=f"{title_prefix} Score Distribution")
        out["factor_distribution"] = path

        path = out_dir / "funnel.png"
        if _plot_funnel(score, coverage, n_groups, path, title=f"{title_prefix} Selection Funnel"):
            out["funnel"] = path

    return out


def _setup_plot_style() -> None:
    names = {font.name for font in fm.fontManager.ttflist}
    for name in ("Arial Unicode MS", "PingFang SC", "Heiti SC", "STHeiti", "SimHei", "WenQuanYi Micro Hei"):
        if name in names:
            plt.rcParams["font.family"] = name
            break
    plt.rcParams.update(
        {
            "axes.unicode_minus": False,
            "axes.titlesize": 15,
            "axes.labelsize": 11,
            "legend.fontsize": 10,
            "xtick.labelsize": 10,
            "ytick.labelsize": 10,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
        }
    )


def _read_frame(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    if "date" in frame.columns and not isinstance(frame.index, pd.DatetimeIndex):
        frame = frame.set_index("date")
    if not isinstance(frame.index, pd.DatetimeIndex):
        try:
            frame.index = pd.to_datetime(frame.index, format="mixed")
        except Exception:
            pass
    if isinstance(frame.index, pd.DatetimeIndex):
        return frame.sort_index()
    return frame


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _remove_deprecated_charts(out_dir: Path) -> None:
    for name in DEPRECATED_CHART_FILES:
        path = out_dir / name
        if path.exists():
            path.unlink()


def _title_prefix(root: Path, params: dict[str, Any]) -> str:
    raw = (
        params.get("factor_code")
        or params.get("factor_name")
        or params.get("name")
        or root.name
        or "Factor"
    )
    text = str(raw).replace("-", "_").replace(" ", "_")
    return text.upper() if text and text.lower() == text else text


def _nav_title(title_prefix: str, rebalance_period: int | None, n_groups: int | None) -> str:
    suffix: list[str] = []
    if rebalance_period:
        suffix.append(f"{rebalance_period}d")
    if n_groups:
        suffix.append(f"{n_groups} groups")
    tail = f" ({', '.join(suffix)})" if suffix else ""
    return f"{title_prefix} Long / Benchmark / Excess NAV{tail}"


def _int_or_none(value: Any) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(value)
    except Exception:
        return None


def _as_group_frame(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out.columns = [f"G{i + 1}" for i in range(len(out.columns))]
    return out


def _line_palette(n: int, *, cmap_name: str = "tab10") -> list[Any]:
    cmap = plt.get_cmap(cmap_name)
    if n <= 1:
        return [cmap(0.5)]
    return [cmap(x) for x in np.linspace(0.05, 0.95, n)]


def _group_colors(n: int) -> list[Any]:
    return [cm.RdYlGn(p) for p in np.linspace(0.05, 0.95, max(n, 1))]


def _style_axis(ax: plt.Axes, *, percent_y: bool = False) -> None:
    ax.grid(True, color=LIGHT_GRID, linewidth=0.8, alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.tick_params(axis="both", length=4, width=0.8)
    if percent_y:
        ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))


def _safe_tight_layout(fig: plt.Figure) -> None:
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="This figure includes Axes that are not compatible with tight_layout.*",
            category=UserWarning,
        )
        fig.tight_layout()


def _plot_long_excess_drawdown(
    nav: pd.DataFrame,
    drawdown: pd.DataFrame | None,
    path: Path,
    *,
    title: str,
) -> None:
    nav = nav.dropna(how="all").astype(float)
    dd = _drawdown_source(nav, drawdown)
    fig, (ax_nav, ax_dd) = plt.subplots(
        2,
        1,
        figsize=(18, 9.5),
        sharex=True,
        gridspec_kw={"height_ratios": [3.15, 1.0], "hspace": 0.08},
    )
    series_spec = [
        ("long_nav", "Long NAV", BLUE, 1.45),
        ("benchmark_nav", "Benchmark NAV", GRAY, 1.25),
        (_first_existing(nav, ("long_excess_nav", "long_relative_nav")), "Excess NAV", RED, 1.35),
    ]
    for col, label, color, width in series_spec:
        if col and col in nav:
            s = nav[col].dropna()
            if len(s):
                ax_nav.plot(s.index, s.values, color=color, linewidth=width, label=label)
    ax_nav.set_title(title, pad=10)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False, ncol=3)
    _style_axis(ax_nav)

    dd_specs = [
        (_first_existing(dd, ("long_drawdown", "long_nav")), "Long DD", BLUE),
        (_first_existing(dd, ("long_relative_drawdown", "long_excess_drawdown", "long_relative_nav", "long_excess_nav")), "Excess DD", RED),
    ]
    min_dd = 0.0
    for col, label, color in dd_specs:
        if col and col in dd:
            s = dd[col].dropna().astype(float)
            if len(s):
                min_dd = min(min_dd, float(s.min()))
                ax_dd.fill_between(s.index, s.to_numpy(), 0.0, color=color, alpha=0.17, label=label)
                ax_dd.plot(s.index, s.values, color=color, linewidth=0.9)
    ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
    ax_dd.legend(loc="lower left", frameon=False, ncol=2)
    _style_axis(ax_dd, percent_y=True)

    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_single_nav_drawdown(
    nav: pd.DataFrame,
    drawdown: pd.DataFrame | None,
    path: Path,
    *,
    title: str,
    nav_col: str,
    label: str,
    color: str,
) -> bool:
    nav = nav.dropna(how="all").astype(float)
    if nav_col not in nav:
        return False
    s = nav[nav_col].dropna()
    if s.empty:
        return False

    fig, (ax_nav, ax_dd) = plt.subplots(
        2,
        1,
        figsize=(18, 9.5),
        sharex=True,
        gridspec_kw={"height_ratios": [3.15, 1.0], "hspace": 0.08},
    )
    ax_nav.plot(s.index, s.values, color=color, linewidth=1.45, label=label)
    ax_nav.set_title(title, pad=10)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False)
    _style_axis(ax_nav)

    dd_col = nav_col.replace("_nav", "_drawdown")
    dd = None
    if drawdown is not None and dd_col in drawdown:
        dd = drawdown[dd_col].reindex(s.index).dropna().astype(float)
    if dd is None or dd.empty:
        dd = s / s.cummax() - 1.0
    min_dd = min(0.0, float(dd.min())) if len(dd) else 0.0
    ax_dd.fill_between(dd.index, dd.to_numpy(), 0.0, color=color, alpha=0.18, label=f"{label} DD")
    ax_dd.plot(dd.index, dd.values, color=color, linewidth=0.9)
    ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
    ax_dd.legend(loc="lower left", frameon=False)
    _style_axis(ax_dd, percent_y=True)

    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _drawdown_source(nav: pd.DataFrame, drawdown: pd.DataFrame | None) -> pd.DataFrame:
    if drawdown is not None and not drawdown.dropna(how="all").empty:
        return drawdown.reindex(nav.index).astype(float)
    out = pd.DataFrame(index=nav.index)
    for col in nav.columns:
        s = nav[col].dropna().astype(float)
        if len(s):
            out[col] = (s / s.cummax() - 1.0).reindex(nav.index)
    return out


def _plot_long_short_nav(frame: pd.DataFrame, path: Path, *, title: str) -> None:
    frame = frame.dropna(how="all").astype(float)
    fig, (ax_nav, ax_dd) = plt.subplots(
        2,
        1,
        figsize=(18, 8.8),
        sharex=True,
        gridspec_kw={"height_ratios": [3, 1], "hspace": 0.08},
    )
    spec = [
        ("long_nav", "Long NAV", BLUE),
        ("short_nav", "Short NAV", PURPLE),
        ("long_short_nav", "Long-Short NAV", RED),
    ]
    for col, label, color in spec:
        if col in frame:
            s = frame[col].dropna()
            ax_nav.plot(s.index, s.values, color=color, linewidth=1.35, label=label)
    ax_nav.set_title(title, pad=10)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False, ncol=3)
    _style_axis(ax_nav)

    dd_base = frame["long_short_nav"] if "long_short_nav" in frame else frame.iloc[:, 0]
    dd = dd_base / dd_base.cummax() - 1.0
    ax_dd.fill_between(dd.index, dd.to_numpy(), 0.0, color=RED, alpha=0.18, label="Long-Short DD")
    ax_dd.plot(dd.index, dd.values, color=RED, linewidth=0.9)
    ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.legend(loc="lower left", frameon=False)
    _style_axis(ax_dd, percent_y=True)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_nav_lines(
    frame: pd.DataFrame,
    path: Path,
    *,
    title: str,
    ylabel: str,
    colors: list[Any],
    hline: float | None = None,
) -> None:
    frame = frame.dropna(how="all").astype(float)
    fig, ax = plt.subplots(figsize=(18, 5.4))
    for idx, col in enumerate(frame.columns):
        s = frame[col].dropna()
        if len(s):
            ax.plot(s.index, s.values, linewidth=1.2, label=_label(col), color=colors[idx % len(colors)])
    if hline is not None:
        ax.axhline(hline, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_ylabel(ylabel)
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="upper left", frameon=False, ncol=min(4, len(handles)))
    _style_axis(ax)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _series_merge_asof(series: pd.Series, target_index: pd.Index) -> pd.Series:
    source = (
        series.dropna()
        .rename("value")
        .reset_index()
        .rename(columns={series.index.name or "index": "date"})
    )
    target = pd.DataFrame({"date": pd.DatetimeIndex(target_index)})
    if source.empty:
        return pd.Series(index=target_index, dtype=float)
    source["date"] = pd.to_datetime(source["date"])
    aligned = pd.merge_asof(
        target.sort_values("date"),
        source.sort_values("date"),
        on="date",
        direction="backward",
    )
    return pd.Series(aligned["value"].to_numpy(), index=target_index)


def _plot_ic_cumulative_ic(
    ic: pd.DataFrame,
    cumulative_ic: pd.DataFrame | None,
    path: Path,
    *,
    title: str,
    rebalance_period: int | None,
) -> None:
    ic = ic.dropna(how="all").astype(float)
    primary_col = _first_existing(ic, (f"ic_{rebalance_period}d",)) if rebalance_period else None
    primary_col = primary_col or str(ic.columns[0])
    primary = ic[primary_col].dropna()
    if cumulative_ic is not None and not cumulative_ic.dropna(how="all").empty:
        cum = cumulative_ic.astype(float)
        cum_col = _first_existing(cum, (primary_col.replace("ic_", "cumulative_ic_"), str(cum.columns[0])))
        cumulative = _series_merge_asof(cum[cum_col], primary.index) if cum_col else primary.fillna(0.0).cumsum()
    else:
        cumulative = primary.fillna(0.0).cumsum()

    fig, ax_ic = plt.subplots(figsize=(18, 5.9))
    for col in ic.columns:
        s = ic[col].dropna()
        if col == primary_col:
            continue
        ax_ic.plot(s.index, s.values, color="#b8b8b8", linewidth=0.85, alpha=0.7, label=_label(col))
    label = f"IC({rebalance_period}d)" if rebalance_period else _label(primary_col)
    ax_ic.plot(primary.index, primary.values, color=BLUE, linewidth=1.05, label=label)
    ax_ic.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_ic.set_title(title, pad=10)
    ax_ic.set_ylabel("IC")
    _style_axis(ax_ic)

    ax_cum = ax_ic.twinx()
    ax_cum.plot(cumulative.index, cumulative.values, color=RED, linewidth=1.55, label="Cumulative IC")
    ax_cum.set_ylabel("Cum IC")
    ax_cum.spines["top"].set_visible(False)

    lines, labels = ax_ic.get_legend_handles_labels()
    lines2, labels2 = ax_cum.get_legend_handles_labels()
    ax_ic.legend(lines + lines2, labels + labels2, loc="upper left", frameon=False)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_groups_nav(group_nav: pd.DataFrame, path: Path, title_prefix: str) -> None:
    group_nav = group_nav.dropna(how="all").astype(float)
    colors = _group_colors(len(group_nav.columns))
    fig, (ax_nav, ax_bar) = plt.subplots(
        1,
        2,
        figsize=(18, 6.2),
        gridspec_kw={"width_ratios": [2.7, 1.0], "wspace": 0.14},
    )
    for color, col in zip(colors, group_nav.columns, strict=False):
        s = group_nav[col].dropna()
        if len(s):
            ax_nav.plot(s.index, s.values, linewidth=1.05, color=color, label=str(col))
    ax_nav.set_title(f"{title_prefix} Group NAV", pad=8)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False, ncol=min(4, max(1, len(group_nav.columns) // 5 + 1)), fontsize=8)
    _style_axis(ax_nav)

    cumulative_returns: list[float] = []
    labels: list[str] = []
    bar_colors: list[Any] = []
    for color, col in zip(colors, group_nav.columns, strict=False):
        s = group_nav[col].dropna().astype(float)
        if len(s) >= 2 and float(s.iloc[0]) != 0.0:
            cumulative_returns.append(float(s.iloc[-1] / s.iloc[0] - 1.0))
            labels.append(str(col))
            bar_colors.append(color)
    x = np.arange(len(labels), dtype=float)
    if len(labels):
        ax_bar.bar(x, cumulative_returns, color=bar_colors, width=0.72)
        ax_bar.set_xticks(x)
        ax_bar.set_xticklabels(labels, rotation=0)
    ax_bar.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_bar.set_title("Cumulative Return", pad=8)
    ax_bar.set_ylabel("Return")
    _style_axis(ax_bar, percent_y=True)

    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_monthly_heatmap(nav: pd.Series, path: Path, title_prefix: str) -> bool:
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
    fig, ax = plt.subplots(figsize=(12.8, max(3.0, 0.38 * len(pivot) + 2.0)))
    im = ax.imshow(pivot.values, aspect="auto", cmap="RdYlGn", vmin=-0.15, vmax=0.15)
    ax.set_title(f"{title_prefix} Monthly Return Heatmap", pad=10)
    ax.set_xticks(range(12))
    ax.set_xticklabels([str(i) for i in range(1, 13)])
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels([str(x) for x in pivot.index])
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            value = pivot.iloc[i, j]
            if pd.notna(value):
                ax.text(j, i, f"{value:.1%}", ha="center", va="center", fontsize=7.5)
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02, format=mticker.PercentFormatter(1.0))
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_year_summary(frame: pd.DataFrame, path: Path, *, title: str) -> bool:
    return _plot_year_metric_frame(
        frame,
        path,
        title=title,
        bar_cols=("long_cumulative_return", "long_relative_return", "max_drawdown"),
        line_cols=("ic",),
        bar_ylabel="Return / Drawdown",
        line_ylabel="IC",
    )


def _plot_year_relative(frame: pd.DataFrame, path: Path, *, title: str) -> bool:
    return _plot_year_metric_frame(
        frame,
        path,
        title=title,
        bar_cols=("long_relative_return", "relative_max_drawdown"),
        line_cols=("ic", "icir"),
        bar_ylabel="Relative return / drawdown",
        line_ylabel="IC / ICIR",
    )


def _plot_year_metric_frame(
    frame: pd.DataFrame,
    path: Path,
    *,
    title: str,
    bar_cols: tuple[str, ...],
    line_cols: tuple[str, ...],
    bar_ylabel: str,
    line_ylabel: str,
) -> bool:
    plot = frame.set_index("year") if "year" in frame.columns else frame.copy()
    if plot.empty:
        return False

    bars = [c for c in bar_cols if c in plot and plot[c].notna().any()]
    lines = [c for c in line_cols if c in plot and plot[c].notna().any()]
    if not bars and not lines:
        return False

    fig, ax = plt.subplots(figsize=(13.5, 5.6))
    x = np.arange(len(plot.index), dtype=float)
    bar_colors = [BLUE, RED, "#fdbf6f", GRAY]
    if bars:
        width = min(0.74 / max(len(bars), 1), 0.28)
        offsets = (np.arange(len(bars), dtype=float) - (len(bars) - 1) / 2.0) * width
        for idx, col in enumerate(bars):
            values = plot[col].astype(float).to_numpy()
            ax.bar(x + offsets[idx], values, width=width * 0.92, color=bar_colors[idx % len(bar_colors)], label=_label(col))

    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_xlabel("")
    ax.set_ylabel(bar_ylabel)
    ax.set_xticks(x)
    ax.set_xticklabels([str(v) for v in plot.index])
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:.0%}" if abs(x) <= 2 else f"{x:.2f}"))
    ax.grid(True, axis="y", color=LIGHT_GRID, linewidth=0.8, alpha=0.55)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax_line = None
    if lines:
        ax_line = ax.twinx()
        line_colors = [GREEN, PURPLE, BLUE]
        for idx, col in enumerate(lines):
            values = plot[col].astype(float)
            ax_line.plot(x, values.to_numpy(), color=line_colors[idx % len(line_colors)], marker="o", linewidth=1.65, label=_label(col))
        ax_line.set_ylabel(line_ylabel)
        ax_line.yaxis.set_major_formatter(mticker.FuncFormatter(lambda value, _: f"{value:.2f}"))
        ax_line.spines["top"].set_visible(False)
        if len(lines) == 1:
            ax_line.spines["right"].set_color(line_colors[0])
            ax_line.tick_params(axis="y", colors=line_colors[0])
            ax_line.yaxis.label.set_color(line_colors[0])

    handles, labels = ax.get_legend_handles_labels()
    if ax_line is not None:
        line_handles, line_labels = ax_line.get_legend_handles_labels()
        handles += line_handles
        labels += line_labels
    if handles:
        ax.legend(handles, labels, loc="upper left", frameon=False, ncol=min(3, len(handles)))

    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_mean_bar(frame: pd.DataFrame, path: Path, *, title: str) -> None:
    means = frame.mean(skipna=True).dropna()
    if means.empty:
        return
    colors = [RED if v > 0 else BLUE for v in means.values]
    fig, ax = plt.subplots(figsize=(11.5, 5.2))
    ax.bar([str(x) for x in means.index], means.values, color=colors, width=0.75)
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Mean")
    _style_axis(ax)
    plt.setp(ax.get_xticklabels(), rotation=35, ha="right")
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_autocorrelation_series(frame: pd.DataFrame, path: Path, *, title: str) -> bool:
    plot = frame.dropna(how="all").astype(float)
    if plot.empty:
        return False
    if not isinstance(plot.index, pd.DatetimeIndex) or len(plot) < 2:
        _plot_mean_bar(plot, path, title=title)
        return True

    fig, ax = plt.subplots(figsize=(18, 5.6))
    colors = _line_palette(len(plot.columns), cmap_name="viridis")
    for idx, col in enumerate(plot.columns):
        s = plot[col].dropna()
        if len(s):
            ax.plot(s.index, s.values, color=colors[idx % len(colors)], linewidth=1.1, label=_label(col))
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_ylim(-1.05, 1.05)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Cross-sectional autocorrelation")
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, loc="upper left", frameon=False, ncol=min(4, len(handles)))
    _style_axis(ax)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_factor_distribution(score: pd.DataFrame, path: Path, *, title: str) -> None:
    values = score.to_numpy(dtype=float).ravel()
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return
    clipped = values
    if len(values) > 1000:
        lo, hi = np.nanpercentile(values, [0.5, 99.5])
        clipped = values[(values >= lo) & (values <= hi)]
    mean_ts = score.mean(axis=1, skipna=True)
    std_ts = score.std(axis=1, skipna=True)

    fig, (ax_hist, ax_ts) = plt.subplots(
        1,
        2,
        figsize=(15.5, 5.2),
        gridspec_kw={"width_ratios": [1.05, 1.35], "wspace": 0.16},
    )
    ax_hist.hist(clipped, bins=60, color=BLUE, alpha=0.82)
    ax_hist.axvline(float(np.nanmean(values)), color=RED, linewidth=1.2, label="Mean")
    ax_hist.set_title(title, pad=8)
    ax_hist.set_xlabel("Score")
    ax_hist.set_ylabel("Frequency")
    ax_hist.legend(frameon=False)
    _style_axis(ax_hist)

    ax_ts.plot(mean_ts.index, mean_ts.values, color=BLUE, linewidth=1.0, label="Cross-sec mean")
    ax_ts.plot(std_ts.index, std_ts.values, color=RED, linewidth=1.0, label="Cross-sec std")
    ax_ts.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_ts.set_title("Cross-Section Mean / Std", pad=8)
    ax_ts.legend(frameon=False)
    _style_axis(ax_ts)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_funnel(
    score: pd.DataFrame,
    coverage: pd.DataFrame | None,
    n_groups: int | None,
    path: Path,
    *,
    title: str,
) -> bool:
    valid = score.notna().sum(axis=1).astype(float)
    if valid.dropna().empty:
        return False
    # 每组股票数 = 总数/n_groups, 与总数是同一条曲线的线性缩放 — 历史版本画两条线
    # 在双轴上像素级重合 (蓝线被红线盖死)。改为单曲线 + 右侧换算刻度 (secondary_yaxis)。
    groups_div = float(max(int(n_groups or 1), 1))
    fig, ax = plt.subplots(figsize=(18, 5.4))
    ax.plot(valid.index, valid.values, color=BLUE, linewidth=1.2, label="Scored stocks")
    ax_group = ax.secondary_yaxis(
        "right", functions=(lambda x: x / groups_div, lambda x: x * groups_div)
    )
    ax_group.set_ylabel(f"Stocks per group (÷{int(groups_div)})")
    ax_group.spines["right"].set_color(RED)
    ax_group.tick_params(axis="y", colors=RED)
    ax_group.yaxis.label.set_color(RED)
    ax_cov = None
    if coverage is not None and not coverage.empty:
        primary = _first_existing(coverage, ("target_coverage", "coverage", "score_coverage"))
        if primary:
            ax_cov = ax.twinx()
            ax_cov.spines["right"].set_position(("axes", 1.08))
            cov = coverage[primary].dropna().astype(float)
            ax_cov.plot(cov.index, cov.values, color=GREEN, linewidth=1.0, alpha=0.8, label=_label(primary))
            ax_cov.set_ylim(0.0, 1.05)
            ax_cov.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
            ax_cov.set_ylabel("Coverage")
            ax_cov.spines["top"].set_visible(False)
            ax_cov.spines["right"].set_color(GREEN)
            ax_cov.tick_params(axis="y", colors=GREEN)
            ax_cov.yaxis.label.set_color(GREEN)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Scored stock count")
    lines, labels = ax.get_legend_handles_labels()
    if ax_cov is not None:
        lines3, labels3 = ax_cov.get_legend_handles_labels()
        lines += lines3
        labels += labels3
    ax.legend(lines, labels, loc="upper left", frameon=False)
    _style_axis(ax)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_period_stats_table(
    long_nav: pd.DataFrame,
    ic_series: pd.DataFrame | None,
    coverage_series: pd.DataFrame | None,
    path: Path,
    *,
    title: str,
    rebalance_period: int | None,
) -> bool:
    """全区间 + 分年度统计表 (因子语义): 多头累计/年化/超额/回撤/Sharpe/Calmar/IC/ICIR/覆盖率.

    与 strategy Period Stats 表同构 (共用 quant_core.utils.mpl_table 渲染);
    策略侧换手/持仓列在因子语义下替换为 IC/ICIR/覆盖率。
    """
    from quant_core.utils.mpl_table import render_stats_table

    nav_col = _first_existing(long_nav, ("long_nav", "group_top_long_nav"))
    if nav_col is None:
        cands = [c for c in long_nav.columns if str(c).endswith("_long_nav")]
        nav_col = cands[0] if cands else None
    if nav_col is None:
        return False
    prefix = str(nav_col).removesuffix("long_nav")
    bench_col = _first_existing(long_nav, (f"{prefix}benchmark_nav", "benchmark_nav"))

    nav = long_nav[nav_col].dropna().astype(float)
    if len(nav) < 2:
        return False
    if not isinstance(nav.index, pd.DatetimeIndex):
        nav.index = pd.DatetimeIndex(pd.to_datetime(nav.index))
    bench = None
    if bench_col is not None:
        bench = long_nav[bench_col].dropna().astype(float)
        bench.index = pd.DatetimeIndex(pd.to_datetime(bench.index))

    ic = None
    if ic_series is not None and not ic_series.empty:
        ic_col = next((c for c in ic_series.columns if str(c).startswith("ic")), None)
        if ic_col is not None:
            ic = ic_series[ic_col].dropna().astype(float)
            ic.index = pd.DatetimeIndex(pd.to_datetime(ic.index))
    cov = None
    if coverage_series is not None and not coverage_series.empty and "coverage" in coverage_series.columns:
        cov = coverage_series["coverage"].dropna().astype(float)
        cov.index = pd.DatetimeIndex(pd.to_datetime(cov.index))
    # ICIR 年化系数: 日频 IC 序列按调仓周期独立样本数折算
    icir_scale = np.sqrt(252.0 / float(rebalance_period or 20))

    def _seg(label: str, lo: pd.Timestamp, hi: pd.Timestamp) -> list[Any] | None:
        seg_nav = nav.loc[lo:hi]
        if len(seg_nav) < 2:
            return None
        cum = seg_nav.iloc[-1] / seg_nav.iloc[0] - 1.0
        ar = (1.0 + cum) ** (252.0 / max(len(seg_nav) - 1, 1)) - 1.0
        dd = float((seg_nav / seg_nav.cummax() - 1.0).min())
        ret = seg_nav.pct_change().dropna()
        sharpe = float(ret.mean() / ret.std() * np.sqrt(252.0)) if len(ret) > 1 and ret.std() > 0 else np.nan
        calmar = ar / abs(dd) if dd < 0 else np.nan
        exc = np.nan
        if bench is not None:
            seg_b = bench.loc[lo:hi]
            if len(seg_b) >= 2:
                bcum = seg_b.iloc[-1] / seg_b.iloc[0] - 1.0
                bar_ = (1.0 + bcum) ** (252.0 / max(len(seg_b) - 1, 1)) - 1.0
                exc = ar - bar_
        seg_ic = ic.loc[lo:hi] if ic is not None else pd.Series(dtype=float)
        ic_mean = float(seg_ic.mean()) if len(seg_ic) else np.nan
        icir = (
            float(seg_ic.mean() / seg_ic.std() * icir_scale)
            if len(seg_ic) > 1 and seg_ic.std() > 0
            else np.nan
        )
        cov_mean = float(cov.loc[lo:hi].mean()) if cov is not None and len(cov.loc[lo:hi]) else np.nan
        return [label, cum, ar, exc, dd, sharpe, calmar, ic_mean, icir, cov_mean]

    rows: list[list[Any]] = []
    full = _seg("全区间", nav.index[0], nav.index[-1])
    if full:
        rows.append(full)
    for year in sorted(set(nav.index.year)):
        seg = _seg(str(year), pd.Timestamp(year=year, month=1, day=1), pd.Timestamp(year=year, month=12, day=31))
        if seg:
            rows.append(seg)
    if not rows:
        return False

    headers = ["区间", "多头累计", "多头年化", "超额(年化)", "最大回撤", "Sharpe", "Calmar", "IC", "ICIR", "覆盖率"]
    cells = [
        [
            r[0],
            f"{r[1]:+.1%}" if r[1] == r[1] else "—",
            f"{r[2]:+.1%}" if r[2] == r[2] else "—",
            f"{r[3]:+.1%}" if r[3] == r[3] else "—",
            f"{r[4]:.1%}" if r[4] == r[4] else "—",
            f"{r[5]:.2f}" if r[5] == r[5] else "—",
            f"{r[6]:.2f}" if r[6] == r[6] else "—",
            f"{r[7]:+.4f}" if r[7] == r[7] else "—",
            f"{r[8]:.2f}" if r[8] == r[8] else "—",
            f"{r[9]:.1%}" if r[9] == r[9] else "—",
        ]
        for r in rows
    ]
    return render_stats_table(headers, cells, path, title=title)


def _first_existing(frame: pd.DataFrame, names: tuple[str | None, ...]) -> str | None:
    for name in names:
        if name and name in frame.columns:
            return str(name)
    return None


def _label(value: Any) -> str:
    mapping = {
        "long_nav": "Long NAV",
        "benchmark_nav": "Benchmark NAV",
        "long_relative_nav": "Excess NAV",
        "long_excess_nav": "Excess NAV",
        "long_short_nav": "Long-Short NAV",
        "short_nav": "Short NAV",
        "long_cumulative_return": "Long cumulative return",
        "long_relative_return": "Excess return",
        "long_annualized_return": "Long annualized return",
        "long_relative_annualized_return": "Excess annualized return",
        "max_drawdown": "Max drawdown",
        "relative_max_drawdown": "Excess max drawdown",
        "target_coverage": "Coverage",
        "market_coverage": "Market coverage",
        "score_coverage": "Score coverage",
        "coverage": "Coverage",
        "ic": "IC",
        "icir": "ICIR",
    }
    text = str(value)
    if text.startswith("ic_") and text.endswith("d"):
        return f"IC({text.removeprefix('ic_')})"
    if text.startswith("cumulative_ic_") and text.endswith("d"):
        return f"Cumulative IC({text.removeprefix('cumulative_ic_')})"
    return mapping.get(text, text)


__all__ = ["render_score_backtest_charts"]
