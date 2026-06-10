"""Standard charts for strategy backtest outputs.

This module mirrors the visual language of ``quant_core.factor.charts`` while
remaining independent from the factor package.  It can render directly from a
``BacktestResult``/``StrategyResult`` object or rebuild charts from an existing
strategy artifact directory containing ``nav.csv`` and optional portfolio files.
"""

# ruff: noqa: E402,I001
from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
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
ORANGE = "#fdbf6f"


def render_strategy_backtest_charts(
    result: Any,
    strat_dir: str | Path,
    charts_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Render standard strategy charts from an in-memory backtest result.

    Args:
        result: ``StrategyResult`` or ``BacktestResult``-like object exposing
            ``nav``, ``portfolio``, ``trades``, ``positions`` and ``summary``.
        strat_dir: Strategy artifact directory, used for the title and default
            ``charts`` subdirectory.
        charts_dir: Optional output directory. Defaults to ``strat_dir/charts``.

    Returns:
        Mapping from chart key to PNG path. Missing optional inputs are skipped.
    """

    root = Path(strat_dir)
    out_dir = Path(charts_dir) if charts_dir is not None else root / "charts"
    nav_obj = getattr(result, "nav", None)
    nav = _as_series(getattr(nav_obj, "nav", None), name="strategy_nav")
    benchmark_nav = _as_series(getattr(nav_obj, "benchmark_nav", None), name="benchmark_nav")
    return _render_charts(
        nav=nav,
        benchmark_nav=benchmark_nav,
        portfolio=_as_frame(getattr(result, "portfolio", None)),
        trades=_as_frame(getattr(result, "trades", None)),
        positions=_as_frame(getattr(result, "positions", None)),
        summary=getattr(result, "summary", {}) or {},
        title_prefix=_title_prefix(root, getattr(result, "strategy_code", None)),
        out_dir=out_dir,
    )


def render_strategy_backtest_charts_from_files(
    strat_dir: str | Path,
    charts_dir: str | Path | None = None,
) -> dict[str, Path]:
    """Rebuild strategy charts from an existing strategy artifact directory."""

    root = Path(strat_dir)
    out_dir = Path(charts_dir) if charts_dir is not None else root / "charts"
    nav_df = _read_csv_frame(root / "nav.csv")
    nav = pd.Series(dtype=float, name="strategy_nav")
    if nav_df is not None and "unit_net_value" in nav_df:
        nav = _as_series(nav_df["unit_net_value"], name="strategy_nav")

    benchmark_df = _read_csv_frame(root / "benchmark_nav.csv")
    benchmark_nav = None
    if benchmark_df is not None and "benchmark_nav" in benchmark_df:
        benchmark_nav = _as_series(benchmark_df["benchmark_nav"], name="benchmark_nav")

    summary = _read_json(root / "summary.json")
    return _render_charts(
        nav=nav,
        benchmark_nav=benchmark_nav,
        portfolio=_read_parquet_frame(root / "portfolio.parquet"),
        trades=_read_csv_frame(root / "trades.csv"),
        positions=_read_parquet_frame(root / "positions.parquet"),
        summary=summary,
        title_prefix=_title_prefix(root, summary.get("strategy_name")),
        out_dir=out_dir,
    )


def _render_charts(
    *,
    nav: pd.Series,
    benchmark_nav: pd.Series | None,
    portfolio: pd.DataFrame | None,
    trades: pd.DataFrame | None,
    positions: pd.DataFrame | None,
    summary: dict[str, Any],
    title_prefix: str,
    out_dir: Path,
) -> dict[str, Path]:
    _setup_plot_style()
    out_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, Path] = {}

    nav_frame = _build_nav_frame(nav, benchmark_nav)
    if len(nav_frame.dropna(how="all")) >= 2:
        for key, filename in (("nav", "nav.png"), ("long_nav", "long_nav.png")):
            path = out_dir / filename
            _plot_strategy_nav(
                nav_frame,
                path,
                title=f"{title_prefix} Strategy / Benchmark / Relative NAV",
            )
            out[key] = path

        path = out_dir / "drawdown.png"
        _plot_drawdown(nav_frame, path, title=f"{title_prefix} Drawdown")
        out["drawdown"] = path

        path = out_dir / "annual_heatmap.png"
        if _plot_monthly_heatmap(nav_frame["strategy_nav"], path, title_prefix):
            out["annual_heatmap"] = path

        path = out_dir / "annual_table_actual.png"
        if _plot_annual_summary(nav_frame, path, title=f"{title_prefix} Yearly Summary"):
            out["annual_table_actual"] = path

        path = out_dir / "period_stats_table.png"
        if _plot_period_stats_table(
            nav_frame, trades, positions, portfolio, path,
            title=f"{title_prefix} Period Stats (Full + Yearly)",
        ):
            out["period_stats_table"] = path

        path = out_dir / "rolling_metrics.png"
        if _plot_rolling_metrics(nav_frame, path, title=f"{title_prefix} Rolling Metrics"):
            out["rolling_metrics"] = path

    if portfolio is not None and not portfolio.empty:
        path = out_dir / "portfolio_exposure.png"
        if _plot_portfolio_exposure(portfolio, path, title=f"{title_prefix} Exposure / Cash"):
            out["portfolio_exposure"] = path

    if trades is not None and not trades.empty:
        path = out_dir / "trade_activity.png"
        if _plot_trade_activity(trades, path, title=f"{title_prefix} Trade Activity"):
            out["trade_activity"] = path

    if positions is not None and not positions.empty:
        path = out_dir / "position_count.png"
        if _plot_position_count(positions, path, title=f"{title_prefix} Position Count / Concentration"):
            out["position_count"] = path

    if summary:
        path = out_dir / "summary_snapshot.png"
        if _plot_summary_snapshot(summary, path, title=f"{title_prefix} Summary Snapshot"):
            out["summary_snapshot"] = path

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


def _as_series(value: Any, *, name: str) -> pd.Series:
    if value is None:
        return pd.Series(dtype=float, name=name)
    if isinstance(value, pd.DataFrame):
        if value.empty:
            return pd.Series(dtype=float, name=name)
        value = value.iloc[:, 0]
    if not isinstance(value, pd.Series):
        return pd.Series(value, dtype=float, name=name)
    out = value.copy()
    out.name = name
    if not isinstance(out.index, pd.DatetimeIndex):
        out.index = pd.to_datetime(out.index, errors="coerce")
    out = out.loc[out.index.notna()]
    return pd.to_numeric(out, errors="coerce").sort_index()


def _as_frame(value: Any) -> pd.DataFrame | None:
    if value is None:
        return None
    if isinstance(value, pd.DataFrame):
        out = value.copy()
    else:
        try:
            out = pd.DataFrame(value)
        except Exception:
            return None
    if out.empty:
        return out
    if "date" in out.columns:
        out["date"] = pd.to_datetime(out["date"], errors="coerce")
        out = out.set_index("date")
    elif "datetime" in out.columns:
        out["datetime"] = pd.to_datetime(out["datetime"], errors="coerce")
    if isinstance(out.index, pd.DatetimeIndex):
        return out.sort_index()
    try:
        out.index = pd.to_datetime(out.index, errors="coerce")
        out = out.loc[out.index.notna()].sort_index()
    except Exception:
        pass
    return out


def _read_csv_frame(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_csv(path)
    for col in ("date", "datetime", "trading_datetime"):
        if col in frame.columns:
            frame[col] = pd.to_datetime(frame[col], errors="coerce")
            if col == "date":
                frame = frame.set_index("date")
            break
    return frame


def _read_parquet_frame(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    frame = pd.read_parquet(path)
    return _as_frame(frame)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _title_prefix(root: Path, explicit: Any = None) -> str:
    raw = explicit or root.name or "Strategy"
    text = str(raw).replace("-", "_").replace(" ", "_")
    return text.upper() if text and text.lower() == text else text


def _build_nav_frame(nav: pd.Series, benchmark_nav: pd.Series | None) -> pd.DataFrame:
    frame = pd.DataFrame({"strategy_nav": nav.dropna().astype(float)})
    if benchmark_nav is not None and len(benchmark_nav.dropna()):
        bench = benchmark_nav.dropna().astype(float)
        aligned = bench.reindex(frame.index).ffill()
        frame["benchmark_nav"] = aligned
        rel = _relative_nav(frame["strategy_nav"], aligned)
        if rel.notna().any():
            frame["excess_nav"] = rel
    return frame.dropna(how="all")


def _relative_nav(strategy_nav: pd.Series, benchmark_nav: pd.Series) -> pd.Series:
    joined = pd.concat([strategy_nav.rename("strategy"), benchmark_nav.rename("benchmark")], axis=1).dropna()
    if joined.empty:
        return pd.Series(index=strategy_nav.index, dtype=float)
    base = joined["strategy"].iloc[0] / joined["benchmark"].iloc[0]
    if not np.isfinite(base) or abs(base) < 1e-12:
        return pd.Series(index=strategy_nav.index, dtype=float)
    rel = (joined["strategy"] / joined["benchmark"]) / base
    return rel.reindex(strategy_nav.index)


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


def _drawdown(series: pd.Series) -> pd.Series:
    s = series.dropna().astype(float)
    return s / s.cummax() - 1.0


def _plot_strategy_nav(frame: pd.DataFrame, path: Path, *, title: str) -> None:
    frame = frame.dropna(how="all").astype(float)
    fig, (ax_nav, ax_dd) = plt.subplots(
        2,
        1,
        figsize=(18, 9.5),
        sharex=True,
        gridspec_kw={"height_ratios": [3.15, 1.0], "hspace": 0.08},
    )
    specs = [
        ("strategy_nav", "Strategy NAV", BLUE, 1.45),
        ("benchmark_nav", "Benchmark NAV", GRAY, 1.25),
        ("excess_nav", "Relative NAV", RED, 1.35),
    ]
    for col, label, color, width in specs:
        if col in frame:
            s = frame[col].dropna()
            if len(s):
                ax_nav.plot(s.index, s.values, color=color, linewidth=width, label=label)
    ax_nav.set_title(title, pad=10)
    ax_nav.set_ylabel("NAV")
    ax_nav.legend(loc="upper left", frameon=False, ncol=3)
    _style_axis(ax_nav)

    min_dd = 0.0
    for col, label, color in (("strategy_nav", "Strategy DD", BLUE), ("excess_nav", "Relative DD", RED)):
        if col not in frame:
            continue
        dd = _drawdown(frame[col])
        if dd.empty:
            continue
        min_dd = min(min_dd, float(dd.min()))
        ax_dd.fill_between(dd.index, dd.to_numpy(), 0.0, color=color, alpha=0.17, label=label)
        ax_dd.plot(dd.index, dd.values, color=color, linewidth=0.9)
    ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
    ax_dd.legend(loc="lower left", frameon=False, ncol=2)
    _style_axis(ax_dd, percent_y=True)

    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def _plot_drawdown(frame: pd.DataFrame, path: Path, *, title: str) -> None:
    fig, ax = plt.subplots(figsize=(18, 5.2))
    specs = [("strategy_nav", "Strategy DD", BLUE), ("benchmark_nav", "Benchmark DD", GRAY), ("excess_nav", "Excess DD", RED)]
    min_dd = 0.0
    for col, label, color in specs:
        if col not in frame:
            continue
        dd = _drawdown(frame[col])
        if dd.empty:
            continue
        min_dd = min(min_dd, float(dd.min()))
        ax.fill_between(dd.index, dd.to_numpy(), 0.0, color=color, alpha=0.13, label=label)
        ax.plot(dd.index, dd.values, color=color, linewidth=1.0)
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Drawdown")
    ax.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
    ax.legend(loc="lower left", frameon=False, ncol=3)
    _style_axis(ax, percent_y=True)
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


def _plot_annual_summary(frame: pd.DataFrame, path: Path, *, title: str) -> bool:
    yearly = _yearly_metrics(frame)
    if yearly.empty:
        return False
    bar_cols = [c for c in ("strategy_return", "benchmark_return", "excess_return") if c in yearly]
    if not bar_cols:
        return False
    fig, ax = plt.subplots(figsize=(13.5, 5.6))
    x = np.arange(len(yearly.index), dtype=float)
    colors = [BLUE, GRAY, RED]
    width = min(0.74 / max(len(bar_cols), 1), 0.28)
    offsets = (np.arange(len(bar_cols), dtype=float) - (len(bar_cols) - 1) / 2.0) * width
    for idx, col in enumerate(bar_cols):
        ax.bar(x + offsets[idx], yearly[col].to_numpy(dtype=float), width=width * 0.92, color=colors[idx], label=_label(col))
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_ylabel("Return")
    ax.set_xticks(x)
    ax.set_xticklabels([str(v) for v in yearly.index])
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
    _style_axis(ax)

    if "max_drawdown" in yearly:
        ax_line = ax.twinx()
        ax_line.plot(x, yearly["max_drawdown"].to_numpy(dtype=float), color=PURPLE, marker="o", linewidth=1.55, label="Max drawdown")
        ax_line.set_ylabel("Max drawdown")
        ax_line.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
        ax_line.spines["top"].set_visible(False)
        line_handles, line_labels = ax_line.get_legend_handles_labels()
    else:
        line_handles, line_labels = [], []

    handles, labels = ax.get_legend_handles_labels()
    if handles or line_handles:
        ax.legend(handles + line_handles, labels + line_labels, loc="upper left", frameon=False, ncol=min(4, len(handles) + len(line_handles)))
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_period_stats_table(
    nav_frame: pd.DataFrame,
    trades: pd.DataFrame | None,
    positions: pd.DataFrame | None,
    portfolio: pd.DataFrame | None,
    path: Path,
    *,
    title: str,
) -> bool:
    """全区间 + 分年度统计表: 累计/年化/超额(年化)/最大回撤/Sharpe/Calmar/换手率/平均持仓数."""
    nav = nav_frame["strategy_nav"].dropna().astype(float)
    if len(nav) < 2:
        return False
    bench = nav_frame["benchmark_nav"].dropna().astype(float) if "benchmark_nav" in nav_frame else None
    tr = None
    if trades is not None and not trades.empty and {"last_quantity", "last_price"} <= set(trades.columns):
        tr = trades.copy()
        dt_col = "datetime" if "datetime" in tr.columns else tr.columns[0]
        tr.index = pd.DatetimeIndex(pd.to_datetime(tr[dt_col]))
        tr["__amt"] = tr["last_quantity"].astype(float) * tr["last_price"].astype(float)
    pos = None
    if positions is not None and not positions.empty:
        pos = positions.copy()
        if not isinstance(pos.index, pd.DatetimeIndex):
            pos.index = pd.DatetimeIndex(pd.to_datetime(pos.index))
    pf = None
    if portfolio is not None and not portfolio.empty and "total_value" in portfolio.columns:
        pf = portfolio.copy()
        if not isinstance(pf.index, pd.DatetimeIndex):
            pf.index = pd.DatetimeIndex(pd.to_datetime(pf.index))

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
        tov = np.nan
        if tr is not None and pf is not None:
            seg_amt = float(tr.loc[lo:hi, "__amt"].sum()) / 2.0  # 单边
            seg_tv = pf.loc[lo:hi, "total_value"]
            years = max((seg_nav.index[-1] - seg_nav.index[0]).days / 365.25, 1.0 / 252)
            if len(seg_tv) and float(seg_tv.mean()) > 0:
                tov = seg_amt / float(seg_tv.mean()) / years  # 年化单边换手 (倍)
        nh = np.nan
        if pos is not None:
            daily_n = pos.loc[lo:hi].groupby(level=0).size()
            nh = float(daily_n.reindex(seg_nav.index).fillna(0).mean())
        return [label, cum, ar, exc, dd, sharpe, calmar, tov, nh]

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

    headers = ["区间", "累计收益", "年化收益", "超额(年化)", "最大回撤", "Sharpe", "Calmar", "换手率(年化)", "平均持仓数"]
    cells: list[list[str]] = []
    for r in rows:
        cells.append([
            r[0],
            f"{r[1]:+.1%}" if r[1] == r[1] else "—",
            f"{r[2]:+.1%}" if r[2] == r[2] else "—",
            f"{r[3]:+.1%}" if r[3] == r[3] else "—",
            f"{r[4]:.1%}" if r[4] == r[4] else "—",
            f"{r[5]:.2f}" if r[5] == r[5] else "—",
            f"{r[6]:.2f}" if r[6] == r[6] else "—",
            f"{r[7]:.2f}x" if r[7] == r[7] else "—",
            f"{r[8]:.1f}" if r[8] == r[8] else "—",
        ])

    fig_h = 0.62 + 0.42 * (len(cells) + 1)
    fig, ax = plt.subplots(figsize=(13.5, fig_h))
    ax.axis("off")
    table = ax.table(cellText=cells, colLabels=headers, loc="center", cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(10.5)
    table.scale(1.0, 1.55)
    for (row, _col), cell in table.get_celld().items():
        cell.set_edgecolor("#d9d9d9")
        if row == 0:
            cell.set_facecolor("#2f5597")
            cell.set_text_props(color="white", fontweight="bold")
        elif cells[row - 1][0] == "全区间":
            cell.set_facecolor("#dce6f4")
            cell.set_text_props(fontweight="bold")
        elif row % 2 == 0:
            cell.set_facecolor("#f5f7fa")
    ax.set_title(title, pad=14)
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _yearly_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    nav = frame["strategy_nav"].dropna().astype(float)
    if len(nav) < 2:
        return pd.DataFrame()
    grouped = nav.groupby(nav.index.year)
    yearly = pd.DataFrame(index=sorted(grouped.groups))
    yearly["strategy_return"] = grouped.last() / grouped.first() - 1.0
    yearly["max_drawdown"] = _drawdown(nav).groupby(nav.index.year).min()
    if "benchmark_nav" in frame:
        bench = frame["benchmark_nav"].dropna().astype(float)
        if len(bench) >= 2:
            bgrouped = bench.groupby(bench.index.year)
            yearly["benchmark_return"] = bgrouped.last() / bgrouped.first() - 1.0
            joined = pd.concat([yearly["strategy_return"], yearly["benchmark_return"]], axis=1).dropna()
            yearly["excess_return"] = np.nan
            yearly.loc[joined.index, "excess_return"] = (1 + joined["strategy_return"]) / (1 + joined["benchmark_return"]) - 1.0
    return yearly


def _plot_rolling_metrics(frame: pd.DataFrame, path: Path, *, title: str) -> bool:
    nav = frame["strategy_nav"].dropna().astype(float)
    if len(nav) < 64:
        return False
    ret = nav.pct_change(fill_method=None)
    rolling_63 = ret.rolling(63, min_periods=20).mean() * 252
    rolling_252 = ret.rolling(252, min_periods=60).mean() * 252
    rolling_dd = nav / nav.rolling(252, min_periods=60).max() - 1.0

    fig, ax_ret = plt.subplots(figsize=(18, 5.6))
    ax_ret.plot(rolling_63.index, rolling_63.values, color=BLUE, linewidth=1.0, label="63d ann. return")
    ax_ret.plot(rolling_252.index, rolling_252.values, color=GREEN, linewidth=1.0, label="252d ann. return")
    ax_ret.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax_ret.set_title(title, pad=10)
    ax_ret.set_ylabel("Annualized return")
    _style_axis(ax_ret, percent_y=True)

    ax_dd = ax_ret.twinx()
    ax_dd.fill_between(rolling_dd.index, rolling_dd.to_numpy(dtype=float), 0.0, color=RED, alpha=0.12, label="252d drawdown")
    ax_dd.plot(rolling_dd.index, rolling_dd.values, color=RED, linewidth=0.85)
    ax_dd.set_ylabel("Drawdown")
    ax_dd.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
    ax_dd.spines["top"].set_visible(False)

    lines, labels = ax_ret.get_legend_handles_labels()
    lines2, labels2 = ax_dd.get_legend_handles_labels()
    ax_ret.legend(lines + lines2, labels + labels2, loc="upper left", frameon=False, ncol=3)
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_portfolio_exposure(portfolio: pd.DataFrame, path: Path, *, title: str) -> bool:
    frame = portfolio.copy()
    if not isinstance(frame.index, pd.DatetimeIndex):
        return False
    if "total_value" not in frame or "market_value" not in frame:
        return False
    total = pd.to_numeric(frame["total_value"], errors="coerce").replace(0, np.nan)
    market_exposure = pd.to_numeric(frame["market_value"], errors="coerce") / total
    cash_ratio = pd.to_numeric(frame["cash"], errors="coerce") / total if "cash" in frame else None
    unit_nav = pd.to_numeric(frame["unit_net_value"], errors="coerce") if "unit_net_value" in frame else None

    fig, ax = plt.subplots(figsize=(18, 5.6))
    ax.plot(market_exposure.index, market_exposure.values, color=BLUE, linewidth=1.15, label="Market exposure")
    if cash_ratio is not None:
        ax.plot(cash_ratio.index, cash_ratio.values, color=GREEN, linewidth=1.0, label="Cash ratio")
    ax.set_ylim(-0.05, max(1.15, float(np.nanmax(market_exposure.to_numpy(dtype=float))) * 1.08))
    ax.set_title(title, pad=10)
    ax.set_ylabel("Ratio")
    _style_axis(ax, percent_y=True)

    ax_nav = None
    if unit_nav is not None and unit_nav.notna().any():
        ax_nav = ax.twinx()
        ax_nav.plot(unit_nav.index, unit_nav.values, color=GRAY, linewidth=0.95, alpha=0.85, label="Unit NAV")
        ax_nav.set_ylabel("Unit NAV")
        ax_nav.spines["top"].set_visible(False)

    handles, labels = ax.get_legend_handles_labels()
    if ax_nav is not None:
        handles2, labels2 = ax_nav.get_legend_handles_labels()
        handles += handles2
        labels += labels2
    ax.legend(handles, labels, loc="upper left", frameon=False, ncol=min(3, len(handles)))
    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_trade_activity(trades: pd.DataFrame, path: Path, *, title: str) -> bool:
    frame = trades.copy()
    date_col = "trading_datetime" if "trading_datetime" in frame else "datetime" if "datetime" in frame else None
    if date_col is None:
        return False
    dates = pd.to_datetime(frame[date_col], errors="coerce")
    frame = frame.loc[dates.notna()].copy()
    frame.index = dates.loc[dates.notna()]
    if frame.empty:
        return False
    qty = pd.to_numeric(frame.get("last_quantity"), errors="coerce").fillna(0.0)
    price = pd.to_numeric(frame.get("last_price"), errors="coerce").fillna(0.0)
    frame["notional"] = (qty.abs() * price).astype(float)
    frame["transaction_cost"] = pd.to_numeric(frame.get("transaction_cost"), errors="coerce").fillna(0.0)
    monthly = frame.resample("ME").agg(trades=("notional", "size"), notional=("notional", "sum"), cost=("transaction_cost", "sum"))
    if monthly.empty:
        return False

    fig, ax_count = plt.subplots(figsize=(18, 5.6))
    x = np.arange(len(monthly.index), dtype=float)
    ax_count.bar(x, monthly["trades"].to_numpy(dtype=float), color=BLUE, alpha=0.82, width=0.72, label="Trades")
    ax_count.set_title(title, pad=10)
    ax_count.set_ylabel("Trade count")
    ax_count.set_xticks(x[:: max(1, len(x) // 16)])
    ax_count.set_xticklabels([d.strftime("%Y-%m") for d in monthly.index[:: max(1, len(x) // 16)]], rotation=35, ha="right")
    _style_axis(ax_count)

    ax_notional = ax_count.twinx()
    ax_notional.plot(x, monthly["notional"].to_numpy(dtype=float), color=RED, linewidth=1.35, label="Notional")
    if monthly["cost"].abs().sum() > 0:
        ax_notional.plot(x, monthly["cost"].to_numpy(dtype=float), color=PURPLE, linewidth=1.05, label="Transaction cost")
    ax_notional.set_ylabel("Amount")
    ax_notional.spines["top"].set_visible(False)
    ax_notional.yaxis.set_major_formatter(mticker.FuncFormatter(_amount_label))

    handles, labels = ax_count.get_legend_handles_labels()
    handles2, labels2 = ax_notional.get_legend_handles_labels()
    ax_count.legend(handles + handles2, labels + labels2, loc="upper left", frameon=False, ncol=3)
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_position_count(positions: pd.DataFrame, path: Path, *, title: str) -> bool:
    frame = positions.copy()
    if not isinstance(frame.index, pd.DatetimeIndex):
        if "date" not in frame:
            return False
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
        frame = frame.set_index("date")
    if frame.empty:
        return False
    grouped = frame.groupby(frame.index)
    counts = grouped["order_book_id"].nunique() if "order_book_id" in frame else grouped.size()
    concentration = None
    if "market_value" in frame:
        mv = pd.to_numeric(frame["market_value"], errors="coerce").clip(lower=0)
        tmp = frame.assign(_mv=mv)
        total = tmp.groupby(tmp.index)["_mv"].sum().replace(0, np.nan)
        total_aligned = total.reindex(tmp.index)
        hhi = tmp.assign(_w=tmp["_mv"].to_numpy(dtype=float) / total_aligned.to_numpy(dtype=float)).groupby(tmp.index)[
            "_w"
        ].apply(lambda s: float((s.dropna() ** 2).sum()))
        concentration = hhi

    if counts.empty:
        return False
    fig, ax_count = plt.subplots(figsize=(18, 5.4))
    ax_count.plot(counts.index, counts.values, color=BLUE, linewidth=1.15, label="Position count")
    ax_count.set_title(title, pad=10)
    ax_count.set_ylabel("Count")
    _style_axis(ax_count)

    if concentration is not None and concentration.notna().any():
        ax_hhi = ax_count.twinx()
        ax_hhi.plot(concentration.index, concentration.values, color=RED, linewidth=1.0, label="HHI")
        ax_hhi.set_ylabel("Concentration")
        ax_hhi.spines["top"].set_visible(False)
        handles, labels = ax_count.get_legend_handles_labels()
        handles2, labels2 = ax_hhi.get_legend_handles_labels()
        ax_count.legend(handles + handles2, labels + labels2, loc="upper left", frameon=False)
    else:
        ax_count.legend(loc="upper left", frameon=False)

    fig.autofmt_xdate()
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _plot_summary_snapshot(summary: dict[str, Any], path: Path, *, title: str) -> bool:
    keys = [
        "total_returns",
        "annualized_returns",
        "excess_annual_returns",
        "sharpe",
        "information_ratio",
        "max_drawdown",
        "turnover",
        "win_rate",
    ]
    values = []
    labels = []
    for key in keys:
        value = summary.get(key)
        try:
            value = float(value)
        except Exception:
            continue
        if np.isfinite(value):
            values.append(value)
            labels.append(_label(key))
    if not values:
        return False
    colors = [RED if value < 0 else BLUE for value in values]
    fig, ax = plt.subplots(figsize=(11.8, 5.2))
    x = np.arange(len(values), dtype=float)
    ax.bar(x, values, color=colors, width=0.72)
    ax.axhline(0.0, color="#9a9a9a", linewidth=0.8)
    ax.set_title(title, pad=10)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=28, ha="right")
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda value, _: f"{value:.0%}" if abs(value) <= 2 else f"{value:.2f}"))
    _style_axis(ax)
    _safe_tight_layout(fig)
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return True


def _amount_label(value: float, _pos: int) -> str:
    abs_value = abs(value)
    if abs_value >= 1e8:
        return f"{value / 1e8:.1f}e8"
    if abs_value >= 1e4:
        return f"{value / 1e4:.1f}w"
    return f"{value:.0f}"


def _label(value: Any) -> str:
    mapping = {
        "strategy_return": "Strategy return",
        "benchmark_return": "Benchmark return",
        "excess_return": "Excess return",
        "max_drawdown": "Max drawdown",
        "total_returns": "Total return",
        "annualized_returns": "Annualized return",
        "excess_annual_returns": "Excess annual return",
        "sharpe": "Sharpe",
        "information_ratio": "Information ratio",
        "turnover": "Turnover",
        "win_rate": "Win rate",
    }
    return mapping.get(str(value), str(value))


__all__ = [
    "render_strategy_backtest_charts",
    "render_strategy_backtest_charts_from_files",
]
