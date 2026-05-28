"""
agent/skills/factor/backtest/scripts/charts.py

Phase A 因子产物图表渲染. 绘图仅依赖 matplotlib + pandas + numpy;
净值图会通过 MatrixAdapter 读取日频行情 matrix, 把低频事件回测展开为日度曲线。

入口:
    render_factor_charts(round_dir, factor_code) -> dict[name, Path]
    自动扫 round_dir/factors/{factor_code}/ 下 score / coverage /
    backtest 派生的 ic / groups / low_frequency 产物, 生成 AAQ 对齐图表 + AQH 因子诊断图.

设计参考 AAQ qlib/report/blocks/{factor,equity,diagnostic,table}.py
(只搬纯绘图函数, 不引 qlib 业务类).
"""
from __future__ import annotations

import json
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


def _ann_ret_label(series: pd.Series) -> str:
    s = series.dropna()
    if len(s) < 2 or s.iloc[0] == 0:
        return "N/A"
    if isinstance(s.index, pd.DatetimeIndex) and s.index[-1] > s.index[0]:
        years = max((s.index[-1] - s.index[0]).days / 365.25, 1 / 252)
    else:
        years = max(len(s) / 252, 1 / 252)
    ret = (s.iloc[-1] / s.iloc[0]) ** (1 / years) - 1
    return f"{ret:.2%}"


def _drawdown(series: pd.Series) -> pd.Series:
    s = series.dropna()
    if s.empty:
        return s
    return (s / s.cummax() - 1).fillna(0)


def _nav_returns(series: pd.Series) -> pd.Series:
    return series.dropna().pct_change().fillna(0)


def _as_g_columns(df: pd.DataFrame) -> pd.DataFrame:
    """把 group_navs 的 0..N-1 / 任意列名统一成 AAQ 风格 G1..GN."""
    out = df.copy()
    out.columns = [f"G{i + 1}" for i in range(len(out.columns))]
    return out


def _annual_stats_from_nav(nav: pd.Series, benchmark: pd.Series | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """生成 AAQ annual_table_* 需要的 statistic_by_year/statistic_all 等价表."""
    nav = nav.dropna().astype(float)
    if nav.empty:
        empty = pd.DataFrame(columns=["year", "total_ret", "benchmark_ret", "excess_ret", "max_dd", "sharp", "win_rate", "ann_vol"])
        return empty, pd.DataFrame([{}])
    rets = _nav_returns(nav)
    bm_rets = None
    if benchmark is not None and not benchmark.dropna().empty:
        bm = benchmark.reindex(nav.index).ffill().dropna()
        bm_rets = _nav_returns(bm).reindex(rets.index).fillna(0)
    rows = []
    for year, r in rets.groupby(rets.index.year):
        if len(r) == 0:
            continue
        sub_nav = (1 + r).cumprod()
        bm_ret = float((1 + bm_rets.loc[r.index]).prod() - 1) if bm_rets is not None else np.nan
        total_ret = float(sub_nav.iloc[-1] - 1)
        rows.append({
            "year": int(year),
            "total_ret": total_ret,
            "benchmark_ret": bm_ret,
            "excess_ret": total_ret - bm_ret if not np.isnan(bm_ret) else np.nan,
            "max_dd": float(_drawdown(sub_nav).min()),
            "sharp": float(r.mean() / r.std() * np.sqrt(252)) if r.std() else np.nan,
            "win_rate": float((r > 0).mean()),
            "ann_vol": float(r.std() * np.sqrt(252)) if r.std() else np.nan,
        })
    by_year = pd.DataFrame(rows)
    bm_total = np.nan
    if bm_rets is not None and len(bm_rets):
        bm_total = float((1 + bm_rets).cumprod().iloc[-1] - 1)
    stat_all = pd.DataFrame([{
        "ann_ret": (nav.iloc[-1] / nav.iloc[0]) ** (
            1 / max((nav.index[-1] - nav.index[0]).days / 365.25, 1 / 252)
        ) - 1 if isinstance(nav.index, pd.DatetimeIndex) and len(nav) > 1 and nav.iloc[0] else np.nan,
        "total_ret": float(nav.iloc[-1] / nav.iloc[0] - 1) if nav.iloc[0] else np.nan,
        "benchmark_ret": bm_total,
        "excess_ret": float(nav.iloc[-1] / nav.iloc[0] - 1 - bm_total) if not np.isnan(bm_total) and nav.iloc[0] else np.nan,
        "max_dd": float(_drawdown(nav).min()),
        "sharpe": float(rets.mean() / rets.std() * np.sqrt(252)) if rets.std() else np.nan,
        "win_rate": float((rets > 0).mean()),
        "ann_vol": float(rets.std() * np.sqrt(252)) if rets.std() else np.nan,
    }])
    return by_year, stat_all


def _add_is_oos_markers(ax: plt.Axes, is_end: str | None, xlim_right=None) -> None:
    if not is_end:
        return
    is_dt = pd.Timestamp(is_end)
    ax.axvline(is_dt, color="#555", linestyle="--", linewidth=0.8)
    if xlim_right is not None:
        ax.axvspan(is_dt, xlim_right, alpha=0.06, color="#f39c12")


def _load_factor_params(f_dir: Path) -> dict:
    qc_path = f_dir / "factor_quick_check.json"
    if not qc_path.exists():
        return {}
    try:
        return json.loads(qc_path.read_text(encoding="utf-8")).get("params", {})
    except Exception:
        return {}


def _load_adjusted_close_for_score(
    score: pd.DataFrame,
    params: dict,
    *,
    horizon: int,
    entry_lag: int,
) -> pd.DataFrame | None:
    close_field = params.get("close_field")
    if not close_field or score.empty:
        return None
    start = (pd.Timestamp(score.index.min()) - pd.Timedelta(days=10)).strftime("%Y-%m-%d")
    end = (
        pd.Timestamp(score.index.max())
        + pd.Timedelta(days=max(30, int(horizon) * 3 + int(entry_lag) + 10))
    ).strftime("%Y-%m-%d")
    columns = list(score.columns)
    try:
        from quant_core.data.adapter import MatrixAdapter

        adapter = MatrixAdapter()
        close = adapter.get_matrix(close_field, start=start, end=end, columns=columns)
        close.index = pd.to_datetime(close.index)
        close = close.sort_index().reindex(columns=columns).astype(float)
        adj_field = params.get("adj_factor_field")
        if adj_field:
            adj = adapter.get_matrix(adj_field, start=start, end=end, columns=columns)
            adj.index = pd.to_datetime(adj.index)
            adj = adj.sort_index().reindex(index=close.index, columns=columns).ffill().astype(float)
            close = close * adj
        return close
    except Exception:
        return None


def _event_positions(
    signal_dates: pd.DatetimeIndex,
    calendar: pd.DatetimeIndex,
    *,
    horizon: int,
    entry_lag: int,
    hold_until_next: bool = True,
) -> list[tuple[pd.Timestamp, int, int]]:
    raw: list[tuple[pd.Timestamp, int]] = []
    for dt in signal_dates:
        base_pos = int(calendar.searchsorted(pd.Timestamp(dt), side="left"))
        entry_pos = base_pos + max(int(entry_lag), 0)
        if 0 <= entry_pos < len(calendar):
            raw.append((pd.Timestamp(dt), entry_pos))
    positions: list[tuple[pd.Timestamp, int, int]] = []
    for i, (signal_dt, entry_pos) in enumerate(raw):
        if hold_until_next and i + 1 < len(raw):
            exit_pos = min(raw[i + 1][1], len(calendar) - 1)
        else:
            exit_pos = min(entry_pos + int(horizon), len(calendar) - 1)
        if exit_pos > entry_pos:
            positions.append((signal_dt, entry_pos, exit_pos))
    return positions


def _signal_date_sequences(
    signal_dates: pd.DatetimeIndex,
    calendar: pd.DatetimeIndex,
    *,
    horizon: int,
) -> list[pd.DatetimeIndex]:
    """日频 score 拆成 horizon 个起点序列; 稀疏 score 保持单序列兼容旧产物."""
    dates = pd.DatetimeIndex(signal_dates).drop_duplicates().sort_values()
    calendar = pd.DatetimeIndex(calendar).drop_duplicates().sort_values()
    dates = dates[(dates >= calendar.min()) & (dates <= calendar.max())]
    if len(dates) == 0:
        return []
    horizon = max(int(horizon), 1)
    if horizon <= 1 or len(dates) < 2:
        return [dates]
    positions = np.array([int(calendar.searchsorted(dt, side="left")) for dt in dates], dtype=float)
    gaps = np.diff(positions)
    dense_daily = len(gaps) > 0 and float(np.nanmedian(gaps)) <= 1.5
    if not dense_daily:
        return [dates]
    n_offsets = min(horizon, len(dates))
    return [dates[offset::horizon] for offset in range(n_offsets) if len(dates[offset::horizon]) > 0]


def _average_nav_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    if not frames:
        return pd.DataFrame()
    union = frames[0].index
    for frame in frames[1:]:
        union = union.union(frame.index)
    union = pd.DatetimeIndex(union).sort_values()
    aligned = [frame.reindex(union).ffill().fillna(1.0) for frame in frames]
    return sum(aligned) / len(aligned)


def _window_buy_hold_returns(
    adjusted_close: pd.DataFrame,
    members: pd.Index,
    *,
    entry_pos: int,
    exit_pos: int,
) -> pd.Series:
    window = adjusted_close.iloc[entry_pos: exit_pos + 1].reindex(columns=members)
    if window.empty:
        return pd.Series(dtype=float)
    base = window.iloc[0].replace(0, np.nan)
    valid_members = base.dropna().index
    if len(valid_members) == 0:
        return pd.Series(0.0, index=window.index)
    rel = window[valid_members].divide(base[valid_members], axis=1)
    nav = rel.mean(axis=1, skipna=True).ffill().fillna(1.0)
    returns = nav.pct_change(fill_method=None).fillna(0.0)
    return returns


def _compute_daily_factor_navs_single_start(
    score: pd.DataFrame,
    adjusted_close: pd.DataFrame,
    *,
    horizon: int,
    entry_lag: int,
    n_groups: int,
    hold_until_next: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """用一组起点的 T+1 调仓事件展开成日度净值曲线."""
    score = score.copy()
    score.index = pd.to_datetime(score.index)
    score = score.sort_index()
    adjusted_close = adjusted_close.sort_index().reindex(columns=score.columns)
    calendar = pd.DatetimeIndex(adjusted_close.index)
    if score.empty or adjusted_close.empty or len(calendar) < 2:
        return None
    positions = _event_positions(
        pd.DatetimeIndex(score.index),
        calendar,
        horizon=int(horizon),
        entry_lag=int(entry_lag),
        hold_until_next=hold_until_next,
    )
    if not positions:
        return None

    group_cols = [f"G{i + 1}" for i in range(int(n_groups))]
    group_returns = pd.DataFrame(0.0, index=calendar, columns=group_cols)
    benchmark_returns = pd.Series(0.0, index=calendar, name="benchmark_return")

    used_any = False
    for signal_dt, entry_pos, exit_pos in positions:
        f_row = score.loc[signal_dt].dropna()
        if len(f_row) < int(n_groups):
            continue
        entry_prices = adjusted_close.iloc[entry_pos].reindex(f_row.index)
        f_row = f_row[entry_prices.notna()]
        if len(f_row) < int(n_groups):
            continue
        try:
            labels = pd.qcut(f_row.rank(method="first"), int(n_groups), labels=False, duplicates="drop")
        except ValueError:
            continue
        window_idx = adjusted_close.index[entry_pos: exit_pos + 1]
        if len(window_idx) < 2:
            continue
        benchmark_returns.loc[window_idx] = _window_buy_hold_returns(
            adjusted_close,
            pd.Index(f_row.index),
            entry_pos=entry_pos,
            exit_pos=exit_pos,
        ).reindex(window_idx).fillna(0.0)
        for g in range(int(n_groups)):
            members = labels[labels == g].index
            if len(members) == 0:
                continue
            group_returns.loc[window_idx, f"G{g + 1}"] = _window_buy_hold_returns(
                adjusted_close,
                pd.Index(members),
                entry_pos=entry_pos,
                exit_pos=exit_pos,
            ).reindex(window_idx).fillna(0.0)
        used_any = True

    if not used_any:
        return None
    first_entry = min(p[1] for p in positions)
    last_exit = max(p[2] for p in positions)
    group_returns = group_returns.iloc[first_entry: last_exit + 1].fillna(0.0)
    benchmark_returns = benchmark_returns.iloc[first_entry: last_exit + 1].fillna(0.0)
    group_navs = (1.0 + group_returns).cumprod()

    top_col = group_cols[-1]
    bottom_col = group_cols[0]
    long_ret = group_returns[top_col].rename("long_return")
    bottom_ret = group_returns[bottom_col].rename("bottom_return")
    long_short_ret = (long_ret - bottom_ret).rename("long_short_return")
    long_excess_ret = (long_ret - benchmark_returns).rename("long_excess_return")
    nav = pd.concat(
        [
            (1.0 + long_ret).cumprod().rename("long_nav"),
            (1.0 + benchmark_returns).cumprod().rename("benchmark_nav"),
            (1.0 + long_excess_ret).cumprod().rename("long_excess_nav"),
            (1.0 - bottom_ret).cumprod().rename("short_nav"),
            (1.0 + long_short_ret).cumprod().rename("long_short_nav"),
        ],
        axis=1,
    )
    return nav, group_navs


def compute_daily_factor_navs(
    score: pd.DataFrame,
    adjusted_close: pd.DataFrame,
    *,
    horizon: int,
    entry_lag: int,
    n_groups: int,
    hold_until_next: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """用日频复权价把低频 T+1 调仓事件展开为多起点平均日度净值曲线."""
    score = score.copy()
    score.index = pd.to_datetime(score.index)
    score = score.sort_index()
    adjusted_close = adjusted_close.sort_index().reindex(columns=score.columns)
    calendar = pd.DatetimeIndex(adjusted_close.index)
    if score.empty or adjusted_close.empty or len(calendar) < 2:
        return None
    valid_signal_dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    sequences = _signal_date_sequences(valid_signal_dates, calendar, horizon=int(horizon))
    nav_frames: list[pd.DataFrame] = []
    group_frames: list[pd.DataFrame] = []
    for sequence in sequences:
        single = _compute_daily_factor_navs_single_start(
            score.reindex(sequence),
            adjusted_close,
            horizon=horizon,
            entry_lag=entry_lag,
            n_groups=n_groups,
            hold_until_next=hold_until_next,
        )
        if single is None:
            continue
        nav, group_navs = single
        nav_frames.append(nav)
        group_frames.append(group_navs)
    if not nav_frames:
        return None
    return _average_nav_frames(nav_frames), _average_nav_frames(group_frames)


# ━━━━━━━━━━━━━━━━━━━━━━━━━ AAQ 对齐图表积木 ━━━━━━━━━━━━━━━━━━━━━━━━━


def combined_nav_chart(
    equity: pd.Series,
    benchmark: pd.Series | None,
    out_path: Path,
    *,
    strategy_name: str = "",
    benchmark_name: str = "",
    is_end: str | None = None,
    title: str = "",
) -> Path:
    """AAQ 风格 long_nav: 主图净值+右轴超额, 副图回撤."""
    equity = equity.dropna().astype(float)
    if equity.empty:
        return out_path
    if benchmark is not None:
        benchmark = benchmark.reindex(equity.index).ffill().dropna().astype(float)

    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(16, 10), gridspec_kw={"height_ratios": [3, 1]}, sharex=True
    )
    ax_top.plot(
        equity.index,
        equity.values,
        color="#c0392b",
        linewidth=1.4,
        label=f"{strategy_name or '多头'} (年化 {_ann_ret_label(equity)})",
    )
    if benchmark is not None and not benchmark.empty:
        ax_top.plot(
            benchmark.index,
            benchmark.values,
            color="#1a252f",
            linewidth=1.2,
            label=f"基准 {benchmark_name or 'benchmark'} (年化 {_ann_ret_label(benchmark)})",
        )
        common_idx = equity.index.intersection(benchmark.index)
        if len(common_idx) and benchmark.reindex(common_idx).iloc[0] != 0:
            excess = equity.reindex(common_idx) / benchmark.reindex(common_idx)
            excess = excess / excess.iloc[0] - 1
            ax_ex = ax_top.twinx()
            ax_ex.fill_between(excess.index, excess.values, 0, where=excess.values >= 0, color="#e67e22", alpha=0.15)
            ax_ex.fill_between(excess.index, excess.values, 0, where=excess.values < 0, color="#e74c3c", alpha=0.15)
            ax_ex.plot(excess.index, excess.values, color="#e67e22", linewidth=0.9, label="超额收益")
            ax_ex.axhline(0, color="#e67e22", linewidth=0.5, alpha=0.5)
            ax_ex.set_ylabel("超额收益", fontsize=9, color="#e67e22")
            ax_ex.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
            ax_ex.tick_params(axis="y", colors="#e67e22", labelsize=7)
            ax_ex.legend(fontsize=7, loc="upper right")

    ax_top.axhline(1.0, color="#bbb", linestyle=":", linewidth=0.7)
    _add_is_oos_markers(ax_top, is_end, equity.index[-1])
    if not title:
        title = f"多头净值曲线 ({equity.index[0].year}-{equity.index[-1].year})"
    ax_top.set_title(title, fontsize=10, loc="left")
    ax_top.set_ylabel("净值", fontsize=9)
    ax_top.legend(fontsize=8, loc="upper left")
    ax_top.grid(True, alpha=0.15)
    ax_top.tick_params(labelsize=7)

    dd = _drawdown(equity)
    ax_bot.fill_between(dd.index, dd.values, 0, color="#e74c3c", alpha=0.3)
    ax_bot.plot(dd.index, dd.values, color="#e74c3c", linewidth=0.8)
    ax_bot.axhline(0, color="#555", linewidth=0.6)
    ax_bot.set_ylabel("回撤", fontsize=9)
    ax_bot.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
    ax_bot.grid(True, alpha=0.12)
    ax_bot.tick_params(labelsize=7)
    _add_is_oos_markers(ax_bot, is_end, equity.index[-1])
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


def short_nav_chart(
    short_equity: pd.Series | None,
    benchmark: pd.Series | None,
    out_path: Path,
    *,
    strategy_name: str = "",
    benchmark_name: str = "",
    is_end: str | None = None,
) -> Path:
    """AAQ 风格 short_nav. 无空头腿时输出占位图."""
    if short_equity is None or short_equity.dropna().empty:
        fig, ax = plt.subplots(figsize=(16, 6))
        ax.text(0.5, 0.5, "无空头组 / 无空头信号", transform=ax.transAxes,
                ha="center", va="center", fontsize=14, color="#999")
        ax.set_title("空头净值曲线 (无数据)", fontsize=10, loc="left")
        ax.axis("off")
        fig.savefig(out_path, dpi=120, bbox_inches="tight")
        plt.close(fig)
        return out_path
    return combined_nav_chart(
        short_equity,
        benchmark,
        out_path,
        strategy_name=f"{strategy_name or '因子'} (空头)",
        benchmark_name=benchmark_name,
        is_end=is_end,
        title=f"空头净值曲线 ({short_equity.dropna().index[0].year}-{short_equity.dropna().index[-1].year})",
    )


def portfolio_long_short_nav_chart(
    long_equity: pd.Series,
    short_equity: pd.Series | None,
    ls_equity: pd.Series | None,
    out_path: Path,
    *,
    strategy_name: str = "",
    is_end: str | None = None,
) -> Path:
    """AAQ 风格 long_short_nav: 多头、空头、多空三线 + 多空回撤."""
    long_equity = long_equity.dropna().astype(float)
    if long_equity.empty or ((short_equity is None or short_equity.dropna().empty) and (ls_equity is None or ls_equity.dropna().empty)):
        fig, ax = plt.subplots(figsize=(16, 6))
        ax.text(0.5, 0.5, "无空头组 / 无空头信号", transform=ax.transAxes,
                ha="center", va="center", fontsize=14, color="#999")
        ax.set_title("多空对比 (无数据)", fontsize=10, loc="left")
        ax.axis("off")
        fig.savefig(out_path, dpi=120, bbox_inches="tight")
        plt.close(fig)
        return out_path
    if short_equity is not None:
        short_equity = short_equity.reindex(long_equity.index).ffill().dropna().astype(float)
    if ls_equity is not None:
        ls_equity = ls_equity.reindex(long_equity.index).ffill().dropna().astype(float)

    fig, (ax_top, ax_bot) = plt.subplots(
        2, 1, figsize=(16, 10), gridspec_kw={"height_ratios": [3, 1]}, sharex=True
    )
    ax_top.plot(long_equity.index, long_equity.values, color="#c0392b", linewidth=1.4,
                label=f"多头 (年化 {_ann_ret_label(long_equity)})")
    if short_equity is not None and not short_equity.empty:
        ax_top.plot(short_equity.index, short_equity.values, color="#2980b9", linewidth=1.2,
                    label=f"空头 (年化 {_ann_ret_label(short_equity)})")
    if ls_equity is not None and not ls_equity.empty:
        ax_top.plot(ls_equity.index, ls_equity.values, color="#1a252f", linewidth=1.6,
                    label=f"多空 (年化 {_ann_ret_label(ls_equity)})")

    ax_top.axhline(1.0, color="#bbb", linestyle=":", linewidth=0.7)
    _add_is_oos_markers(ax_top, is_end, long_equity.index[-1])
    ax_top.set_title(f"{strategy_name or '因子'} 多空对比 ({long_equity.index[0].year}-{long_equity.index[-1].year})",
                     fontsize=10, loc="left")
    ax_top.set_ylabel("净值", fontsize=9)
    ax_top.legend(fontsize=8, loc="upper left")
    ax_top.grid(True, alpha=0.15)
    ax_top.tick_params(labelsize=7)

    dd_series = ls_equity if ls_equity is not None and not ls_equity.empty else long_equity
    dd = _drawdown(dd_series)
    ax_bot.fill_between(dd.index, dd.values, 0, color="#e74c3c", alpha=0.3)
    ax_bot.plot(dd.index, dd.values, color="#e74c3c", linewidth=0.8)
    ax_bot.axhline(0, color="#555", linewidth=0.6)
    ax_bot.set_ylabel("多空回撤" if ls_equity is not None and not ls_equity.empty else "多头回撤", fontsize=9)
    ax_bot.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))
    ax_bot.grid(True, alpha=0.12)
    ax_bot.tick_params(labelsize=7)
    _add_is_oos_markers(ax_bot, is_end, long_equity.index[-1])
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


def funnel_chart(layer_counts: dict[str, pd.Series], out_path: Path,
                 *, is_end: str | None = None,
                 title: str = "选股漏斗诊断 (各层股票数)") -> Path:
    fig, ax = plt.subplots(figsize=(16, 6))
    palette = ["#2980b9", "#e67e22", "#27ae60", "#e74c3c", "#8e44ad", "#1abc9c", "#f39c12", "#7f8c8d"]
    for i, (name, series) in enumerate(layer_counts.items()):
        s = series.dropna()
        if s.empty:
            continue
        ax.plot(s.index, s.values, label=name, color=palette[i % len(palette)],
                linewidth=1.2, marker="o", markersize=2, alpha=0.85)
    ax.set_yscale("log")
    ax.set_ylabel("股票数", fontsize=9)
    ax.set_xlabel("日期", fontsize=9)
    if is_end:
        is_dt = pd.Timestamp(is_end)
        ax.axvline(is_dt, color="#555", linestyle="--", linewidth=0.8)
        ax.axvspan(is_dt, ax.get_xlim()[1], alpha=0.06, color="#f39c12")
    ax.set_title(title, fontsize=11)
    ax.legend(fontsize=8, ncol=min(4, len(layer_counts)))
    ax.grid(True, alpha=0.15)
    ax.tick_params(labelsize=7)
    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


def annual_heatmap_from_returns(daily_returns: pd.Series, out_path: Path,
                                title: str = "月度收益热力图") -> Path:
    rets = daily_returns.dropna().copy()
    if rets.empty:
        return out_path
    rets.index = pd.to_datetime(rets.index)
    monthly = rets.groupby([rets.index.year, rets.index.month]).sum()
    pivot = monthly.unstack(level=1)
    pivot.columns = [f"{m}月" for m in pivot.columns]
    years = pivot.index.tolist()
    months = pivot.columns.tolist()
    data = pivot.values * 100
    vmax = max(abs(np.nanmin(data)), abs(np.nanmax(data)), 5)
    norm = mcolors.TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax)
    fig, ax = plt.subplots(figsize=(16, max(4, 0.55 * len(years) + 1.5)))
    im = ax.imshow(data, aspect="auto", cmap=plt.cm.RdYlGn, norm=norm)
    ax.set_xticks(range(len(months)))
    ax.set_xticklabels(months, fontsize=9)
    ax.set_yticks(range(len(years)))
    ax.set_yticklabels(years, fontsize=9)
    ax.xaxis.set_ticks_position("bottom")
    for i in range(len(years)):
        for j in range(len(months)):
            val = data[i, j]
            if np.isnan(val):
                continue
            color = "white" if abs(val) > vmax * 0.6 else "black"
            ax.text(j, i, f"{val:+.1f}", ha="center", va="center",
                    fontsize=8, color=color, fontweight="bold")
    cbar = fig.colorbar(im, ax=ax, shrink=0.6, pad=0.02)
    cbar.set_label("月度收益 (%)", fontsize=9)
    cbar.ax.tick_params(labelsize=8)
    ax.set_title(title, fontsize=11, pad=10)
    plt.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out_path


def annual_table_actual_chart(stat_by_year: pd.DataFrame, stat_all: pd.DataFrame | None,
                              out_path: Path, *, title: str = "年度实际业绩表") -> Path:
    df = stat_by_year.copy()
    if "year" in df.columns:
        df = df.set_index("year")
    col_map = {
        "组合收益": "total_ret",
        "基准收益": "benchmark_ret",
        "超额收益": "excess_ret",
        "期初最大回撤": "max_dd",
        "信息比率": "sharp",
        "胜率": "win_rate",
        "期差波动率": "ann_vol",
    }
    display_cols = [label for label, src in col_map.items() if src in df.columns]
    rows = []
    for yr in df.index:
        row = {"年份": str(yr)}
        for label in display_cols:
            src = col_map[label]
            val = df.loc[yr, src]
            if val is None or pd.isna(val):
                row[label] = ""
            elif "ret" in src or "dd" in src or "vol" in src or src == "win_rate":
                row[label] = f"{float(val):+.2%}" if "ret" in src or src == "win_rate" else f"{float(val):.2%}"
            else:
                row[label] = f"{float(val):.2f}"
        rows.append(row)
    if stat_all is not None and len(stat_all):
        s = stat_all.iloc[0]
        row = {"年份": "全样本"}
        for label in display_cols:
            src = col_map[label]
            val = s.get(src, s.get("ann_ret" if src == "total_ret" else src))
            if val is None or pd.isna(val):
                row[label] = ""
            elif "ret" in src or "dd" in src or "vol" in src or src == "win_rate":
                row[label] = f"{float(val):+.2%}" if "ret" in src or src == "win_rate" else f"{float(val):.2%}"
            else:
                row[label] = f"{float(val):.2f}"
        rows.append(row)
    _table_chart(rows, ["年份"] + display_cols, out_path, title=title, diff_colored=False)
    return out_path


def annual_table_diff_chart(stat_by_year: pd.DataFrame, out_path: Path,
                            *, title: str = "期差距矩阵 (与原报告对比, 绿: |<=5pp, 黄: <=10pp, 红: >10pp)") -> Path:
    df = stat_by_year.copy()
    if "year" in df.columns:
        df = df.set_index("year")
    rows = []
    for yr in df.index:
        row = {"年份": str(yr)}
        if "total_ret" in df:
            row["组合实际"] = f"{float(df.loc[yr, 'total_ret']):+.2%}" if not pd.isna(df.loc[yr, "total_ret"]) else ""
        if "excess_ret" in df:
            row["超额实际"] = f"{float(df.loc[yr, 'excess_ret']):+.2%}" if not pd.isna(df.loc[yr, "excess_ret"]) else ""
        if "sharp" in df:
            row["IR实际"] = f"{float(df.loc[yr, 'sharp']):.2f}" if not pd.isna(df.loc[yr, "sharp"]) else ""
        rows.append(row)
    cols = ["年份"] + [c for c in ["组合实际", "超额实际", "IR实际"] if rows and c in rows[0]]
    _table_chart(rows, cols, out_path, title=title, diff_colored=True)
    return out_path


def _table_chart(rows: list[dict], cols: list[str], out_path: Path,
                 *, title: str, diff_colored: bool) -> None:
    header_color = "#1a2744"
    table_data = [[r.get(c, "") for c in cols] for r in rows]
    n_rows = len(table_data)
    n_cols = len(cols)
    fig, ax = plt.subplots(figsize=(max(12, 1.5 * n_cols), max(3, 0.4 * n_rows + 1.5)))
    ax.axis("off")
    tbl = ax.table(cellText=table_data, colLabels=cols, loc="center", cellLoc="center")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.4)
    for j in range(n_cols):
        cell = tbl[0, j]
        cell.set_facecolor(header_color)
        cell.set_text_props(color="white", fontweight="bold")
    for i in range(1, n_rows + 1):
        bg = "#e8edf3" if i == n_rows and not diff_colored else ("#f7f7f7" if i % 2 == 0 else "white")
        for j in range(n_cols):
            cell = tbl[i, j]
            cell.set_facecolor(bg)
            text = cell.get_text().get_text()
            if diff_colored and "pp" in text:
                try:
                    pp_val = abs(float(text.replace("pp", "")))
                    cell.set_facecolor("#d4edda" if pp_val <= 5 else "#fff3cd" if pp_val <= 10 else "#f8d7da")
                except ValueError:
                    pass
    ax.set_title(title, fontsize=11 if not diff_colored else 10, fontweight="bold", pad=15, color=header_color)
    plt.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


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
    equity_by_group = _as_g_columns(equity_by_group)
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
                    label=f"{col} (年化 {ann:.1%})")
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
        ax_bot.set_ylabel(f"{g_cols[-1]} 回撤", fontsize=9)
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


def groups_cumulative_bar(equity_by_group: pd.DataFrame, out_path: Path,
                          title: str = "分组累计收益") -> Path:
    """AAQ 风格 groups_cum: 每组终值净值 - 1."""
    if equity_by_group.empty:
        return out_path
    equity_by_group = _as_g_columns(equity_by_group)
    g_cols = list(equity_by_group.columns)
    values = [(equity_by_group[c].dropna().iloc[-1] - 1.0) if len(equity_by_group[c].dropna()) else np.nan
              for c in g_cols]
    series = pd.Series(values, index=g_cols).dropna()
    if series.empty:
        return out_path

    fig, ax = plt.subplots(figsize=(max(10, len(series) * 0.8), 6))
    colors = _group_colors(len(series))
    bars = ax.bar(series.index, series.values, color=colors, alpha=0.85,
                  edgecolor="#555", linewidth=0.5)
    ax.axhline(0, color="#333", linewidth=0.8)
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=0))
    ax.set_title(title, fontsize=11, loc="left")
    ax.set_xlabel("分组", fontsize=9)
    ax.set_ylabel("累计收益", fontsize=9)
    ax.grid(axis="y", alpha=0.15)
    ax.tick_params(labelsize=8)

    y_span = float(series.max() - series.min()) or 0.01
    for rect, val in zip(bars, series.values):
        x_pos = rect.get_x() + rect.get_width() / 2
        offset = y_span * 0.02
        ax.text(x_pos, val + offset if val >= 0 else val - offset,
                f"{val:.0%}", ha="center",
                va="bottom" if val >= 0 else "top",
                fontsize=9, fontweight="bold")

    plt.tight_layout()
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 4. 年度月度热力 ━━━━━━━━━━━━━━━━━━━━━━━━━


def annual_heatmap_chart(equity_by_group: pd.DataFrame, out_path: Path,
                         group: int | None = None,
                         title: str = "顶组月度收益") -> Path:
    equity_by_group = _as_g_columns(equity_by_group)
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


# ━━━━━━━━━━━━━━━━━━━━━━━━━ 7. 机器学习训练过程 ━━━━━━━━━━━━━━━━━━━━━━━━━


def _load_training_metrics(round_dir: Path) -> pd.DataFrame:
    metrics_path = round_dir / "logs" / "rnn_train_metrics.jsonl"
    if not metrics_path.exists():
        return pd.DataFrame()
    rows = []
    with metrics_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("event") == "epoch":
                rows.append(row)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    for col in ("model_year", "seed", "epoch", "train_batches", "train_obs"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ("train_loss_mean", "mse_mean", "orth_mean", "loss_delta", "val_ic", "best_ic", "lr"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _training_filter_for_factor(factor_code: str) -> tuple[str, str] | None:
    mapping = {
        "RNN_DAY_UNI": ("day", "uni"),
        "RNN_DAY_MULTI": ("day", "multi"),
        "RNN_MS_UNI": ("ms", "uni"),
        "RNN_MS_MULTI": ("ms", "multi"),
    }
    return mapping.get(factor_code)


def training_loss_chart(metrics: pd.DataFrame, out_path: Path,
                        factor_code: str = "") -> Path:
    if metrics.empty:
        return out_path
    required = {"dataset", "mode", "model_year", "seed", "epoch", "train_loss_mean"}
    if not required.issubset(metrics.columns):
        return out_path
    spec = _training_filter_for_factor(factor_code)
    if spec is not None:
        dataset, mode = spec
        metrics = metrics[(metrics["dataset"] == dataset) & (metrics["mode"] == mode)]
    if metrics.empty:
        return out_path
    metrics = metrics.dropna(subset=["model_year", "epoch", "train_loss_mean"]).copy()
    if metrics.empty:
        return out_path
    metrics["model_year"] = metrics["model_year"].astype(int)
    metrics["epoch"] = metrics["epoch"].astype(int)
    keys = ["dataset", "mode", "model_year", "epoch"]
    agg_cols = {
        "train_loss_mean": "mean",
        "mse_mean": "mean",
        "orth_mean": "mean",
        "val_ic": "mean",
        "train_obs": "sum",
    }
    available = {k: v for k, v in agg_cols.items() if k in metrics.columns}
    plot_df = metrics.groupby(keys, dropna=False).agg(available).reset_index().sort_values(keys)

    fig, (ax_loss, ax_ic) = plt.subplots(
        2, 1, figsize=(16, 8), sharex=False,
        gridspec_kw={"height_ratios": [2.2, 1.0]},
    )
    series_keys = list(plot_df[["dataset", "mode", "model_year"]].drop_duplicates().itertuples(index=False, name=None))
    cmap = plt.get_cmap("tab20", max(len(series_keys), 1))
    for i, (dataset, mode, year) in enumerate(series_keys):
        sub = plot_df[
            (plot_df["dataset"] == dataset)
            & (plot_df["mode"] == mode)
            & (plot_df["model_year"] == year)
        ].sort_values("epoch")
        if sub.empty:
            continue
        label = f"{dataset}/{mode}/{int(year)}"
        color = cmap(i)
        ax_loss.plot(
            sub["epoch"],
            sub["train_loss_mean"],
            linewidth=1.2,
            alpha=0.9,
            color=color,
            label=label,
        )
        if "val_ic" in sub and sub["val_ic"].notna().any():
            ax_ic.plot(
                sub["epoch"],
                sub["val_ic"],
                linewidth=1.0,
                alpha=0.85,
                color=color,
                label=label,
            )

    title_scope = factor_code or "RNN"
    ax_loss.set_title(f"{title_scope} 训练 loss 下降轨迹 (seed 均值)", fontsize=11, loc="left")
    ax_loss.set_ylabel("train_loss_mean")
    ax_loss.grid(True, alpha=0.15)
    ax_loss.tick_params(labelsize=8)
    if len(series_keys) <= 14:
        ax_loss.legend(fontsize=7, ncol=2)
    else:
        ax_loss.legend(fontsize=6, ncol=4)

    ax_ic.axhline(0, color="#555", linewidth=0.6)
    ax_ic.set_title("验证 RankIC", fontsize=9, loc="left")
    ax_ic.set_xlabel("epoch")
    ax_ic.set_ylabel("val_ic")
    ax_ic.grid(True, alpha=0.15)
    ax_ic.tick_params(labelsize=8)

    note = []
    if "mse_mean" in metrics.columns:
        note.append("MSE")
    if "orth_mean" in metrics.columns and metrics["orth_mean"].fillna(0).abs().sum() > 0:
        note.append("orth")
    if note:
        ax_loss.text(
            0.01, 0.02,
            "loss = " + " + ".join(note) + "; lines are averaged across seeds",
            transform=ax_loss.transAxes,
            fontsize=8,
            color="#555",
        )
    plt.tight_layout()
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
    horizon_order = (10, 21, 20, 63, 5, 126)

    metrics = _load_training_metrics(round_dir)
    if not metrics.empty:
        loss_path = out_dir / "training_loss.png"
        rendered = training_loss_chart(metrics, loss_path, factor_code=factor_code)
        if rendered.exists():
            out["training_loss"] = rendered

    # 1. 累计 IC — 优先 ic_{h}d.parquet (单 horizon 一文件), 兼容老 ic.parquet (长表)
    ic_series = None
    # 新命名: ic_21d.parquet / ic_20d.parquet (column = ic_{h}d 单列)
    for h in horizon_order:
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

    # 2. groups — 优先 groups_{h}d_group_navs.parquet (group_navs DataFrame),
    #    兼容老 groups_10.parquet
    groups_df = None
    groups_h = None
    for h in horizon_order:
        groups_pq = f_dir / f"groups_{h}d_group_navs.parquet"
        if groups_pq.exists():
            groups_df = pd.read_parquet(groups_pq)
            groups_h = h
            break
    if groups_df is None:
        groups_pq = f_dir / "groups_10.parquet"
        if groups_pq.exists():
            groups_df = pd.read_parquet(groups_pq)
            groups_h = 10
    if groups_df is not None and len(groups_df) >= 2:
        groups_df.index = pd.to_datetime(groups_df.index)
        groups_df = _as_g_columns(groups_df)
        out["groups_nav"] = groups_nav_chart(
            groups_df, out_dir / "groups_nav.png")
        out["groups_cum"] = groups_cumulative_bar(
            groups_df, out_dir / "groups_cum.png",
            title=f"{factor_code} {len(groups_df.columns)}分组累计收益")

    score_df = None
    score_pq = f_dir / "score.parquet"
    if score_pq.exists():
        score_df = pd.read_parquet(score_pq)
        if len(score_df):
            score_df.index = pd.to_datetime(score_df.index)
            score_df = score_df.sort_index()

    # 3. 低频 T+1 标准回测产物 — AAQ 对齐 long_nav / short_nav / long_short_nav / annual_table.
    low_nav = None
    low_drawdown = None
    low_summary = None
    low_h = None
    for h in horizon_order:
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
            low_h = h
            break

    long_equity: pd.Series | None = None
    benchmark: pd.Series | None = None
    short_equity: pd.Series | None = None
    ls_equity: pd.Series | None = None
    daily_nav = None
    daily_groups_df = None
    params = _load_factor_params(f_dir)
    chart_h = int(low_h or groups_h or (params.get("horizons") or [10])[0])
    entry_lag = int(params.get("entry_lag", 1))
    n_groups = int(params.get("n_groups") or (len(groups_df.columns) if groups_df is not None else 10))
    if score_df is not None and len(score_df) and chart_h > 0 and n_groups > 1:
        adjusted_close = _load_adjusted_close_for_score(
            score_df,
            params,
            horizon=chart_h,
            entry_lag=entry_lag,
        )
        if adjusted_close is not None and len(adjusted_close):
            daily_result = compute_daily_factor_navs(
                score_df,
                adjusted_close,
                horizon=chart_h,
                entry_lag=entry_lag,
                n_groups=n_groups,
            )
            if daily_result is not None:
                daily_nav, daily_groups_df = daily_result

    if daily_nav is not None and len(daily_nav) >= 2:
        long_equity = daily_nav["long_nav"].dropna().astype(float)
        benchmark = daily_nav["benchmark_nav"].reindex(long_equity.index).ffill().dropna().astype(float)
        short_equity = daily_nav["short_nav"].reindex(long_equity.index).ffill().dropna().astype(float)
        ls_equity = daily_nav["long_short_nav"].reindex(long_equity.index).ffill().dropna().astype(float)
        if daily_groups_df is not None and len(daily_groups_df) >= 2:
            groups_df = _as_g_columns(daily_groups_df)
            out["groups_nav"] = groups_nav_chart(
                groups_df, out_dir / "groups_nav.png",
                title=f"{factor_code} {len(groups_df.columns)}分组日度净值")
            out["groups_cum"] = groups_cumulative_bar(
                groups_df, out_dir / "groups_cum.png",
                title=f"{factor_code} {len(groups_df.columns)}分组日度累计收益")
    elif low_nav is not None and low_drawdown is not None and len(low_nav) >= 2:
        if "long_nav" in low_nav:
            long_equity = low_nav["long_nav"].dropna().astype(float)
        if "benchmark_nav" in low_nav:
            benchmark = low_nav["benchmark_nav"].reindex(low_nav.index).ffill().dropna().astype(float)
        if "long_short_nav" in low_nav:
            ls_equity = low_nav["long_short_nav"].dropna().astype(float)
    elif groups_df is not None and len(groups_df) >= 2:
        long_equity = groups_df.iloc[:, -1].dropna().astype(float)

    if groups_df is not None and len(groups_df.columns) >= 2:
        low_group = groups_df.iloc[:, 0].dropna().astype(float)
        if len(low_group) >= 2:
            short_rets = -low_group.pct_change().fillna(0)
            short_equity = (1 + short_rets).cumprod()
            short_equity.index = low_group.index
        if ls_equity is None and groups_h is not None:
            ls_pq = f_dir / f"groups_{groups_h}d_long_short_nav.parquet"
            if ls_pq.exists():
                ls_df = pd.read_parquet(ls_pq)
                if len(ls_df):
                    ls_equity = ls_df.iloc[:, 0].dropna().astype(float)
                    ls_equity.index = pd.to_datetime(ls_equity.index)
        if ls_equity is None and len(groups_df.columns) >= 2:
            top = groups_df.iloc[:, -1].dropna().astype(float)
            bot = groups_df.iloc[:, 0].reindex(top.index).ffill().astype(float)
            common_idx = top.index.intersection(bot.index)
            if len(common_idx) >= 2:
                ls_ret = top.reindex(common_idx).pct_change().fillna(0) - bot.reindex(common_idx).pct_change().fillna(0)
                ls_equity = (1 + ls_ret).cumprod()

    if long_equity is not None and len(long_equity.dropna()) >= 2:
        long_equity = long_equity.dropna().astype(float)
        if benchmark is not None:
            benchmark = benchmark.reindex(long_equity.index).ffill().dropna().astype(float)
            if benchmark.empty:
                benchmark = None
        nav_title_prefix = "日度多头净值曲线" if daily_nav is not None else "多头净值曲线"
        out["long_nav"] = combined_nav_chart(
            long_equity, benchmark, out_dir / "long_nav.png",
            strategy_name=factor_code, benchmark_name="等权基准",
            title=f"{factor_code} {nav_title_prefix} ({long_equity.index[0].year}-{long_equity.index[-1].year})")
        out["short_nav"] = short_nav_chart(
            short_equity, benchmark, out_dir / "short_nav.png",
            strategy_name=factor_code, benchmark_name="等权基准")
        out["long_short_nav"] = portfolio_long_short_nav_chart(
            long_equity, short_equity, ls_equity, out_dir / "long_short_nav.png",
            strategy_name=factor_code)
        out["long_benchmark_excess_nav"] = combined_nav_chart(
            long_equity, benchmark, out_dir / "long_benchmark_excess_nav.png",
            strategy_name=factor_code, benchmark_name="等权基准",
            title=f"{factor_code} 日度多头 / 基准 / 超额净值" if daily_nav is not None else f"{factor_code} 多头 / 基准 / 超额净值")

        returns = _nav_returns(long_equity)
        if len(returns):
            out["annual_heatmap"] = annual_heatmap_from_returns(
                returns, out_dir / "annual_heatmap.png",
                title=f"{factor_code} 月度收益热力图")
        stat_by_year, stat_all = _annual_stats_from_nav(long_equity, benchmark)
        if len(stat_by_year):
            out["annual_table_actual"] = annual_table_actual_chart(
                stat_by_year, stat_all, out_dir / "annual_table_actual.png",
                title=f"{factor_code} — 年度实际业绩表")
            out["annual_table_diff"] = annual_table_diff_chart(
                stat_by_year, out_dir / "annual_table_diff.png",
                title=f"{factor_code} — 年度业绩矩阵 (SPEC 年表待接入)")
    elif groups_df is not None and len(groups_df) >= 2:
        out["long_short_nav"] = long_short_nav_chart(
            groups_df, out_dir / "long_short_nav.png")
        out["annual_heatmap"] = annual_heatmap_chart(
            groups_df, out_dir / "annual_heatmap.png")

    if daily_groups_df is not None and len(daily_groups_df):
        synthetic_summary = pd.DataFrame({
            "group": list(_as_g_columns(daily_groups_df).columns),
            "cumulative_return": [
                _as_g_columns(daily_groups_df)[c].dropna().iloc[-1] - 1.0
                for c in _as_g_columns(daily_groups_df).columns
            ],
        })
        out["group_return_bar"] = group_return_bar_chart(
            synthetic_summary, out_dir / "group_return_bar.png",
            title=f"{factor_code} 分组日度累计收益")
    elif low_summary is not None and len(low_summary):
        out["group_return_bar"] = group_return_bar_chart(
            low_summary, out_dir / "group_return_bar.png")
    elif groups_df is not None and len(groups_df):
        synthetic_summary = pd.DataFrame({
            "group": list(groups_df.columns),
            "cumulative_return": [groups_df[c].dropna().iloc[-1] - 1.0 for c in groups_df.columns],
        })
        out["group_return_bar"] = group_return_bar_chart(
            synthetic_summary, out_dir / "group_return_bar.png")

    # 4. score.parquet: 因子分布 + AAQ 漏斗诊断
    if score_df is not None and len(score_df):
        out["factor_distribution"] = factor_distribution_chart(
            score_df, out_dir / "factor_distribution.png")
        n_available = score_df.notna().sum(axis=1).astype(float)
        one_group = (n_available / max(n_groups, 1)).clip(lower=1)
        layer_counts = {
            "L0 可评分股票": n_available,
            "L1 单组容量(估算)": one_group,
            "L2 多空双腿(估算)": (one_group * 2).clip(upper=n_available),
        }
        out["funnel"] = funnel_chart(
            layer_counts, out_dir / "funnel.png",
            title=f"{factor_code} 选股漏斗诊断 (h={low_h or groups_h or ''})")

    # 5. coverage_series.parquet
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
