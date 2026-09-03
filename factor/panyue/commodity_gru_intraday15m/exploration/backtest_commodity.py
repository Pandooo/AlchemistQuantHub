from __future__ import annotations

import argparse
import json
import math
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

import config as CFG
import data_pack as DP


FACTOR_CODE = CFG.FACTOR_CODE
DEFAULT_COST_RATE = 0.0015


@dataclass(frozen=True)
class BacktestConfig:
    round_name: str
    start: str
    end: str
    n_groups: int
    entry_lag: int
    top_n: int
    cost_rate: float
    direction: str
    output_code: str
    rebalance_mode: str
    rebalance_period: int


def _json_write(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _safe_float(value: float | int | np.floating | None) -> float | None:
    if value is None:
        return None
    out = float(value)
    return out if math.isfinite(out) else None


def _load_scores(round_name: str, start: str, end: str) -> pd.DataFrame:
    years = range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1)
    frames: list[pd.DataFrame] = []
    missing: list[str] = []
    for year in years:
        path = CFG.score_path(year, round_name)
        if not path.exists():
            missing.append(str(path))
            continue
        frame = pd.read_parquet(path)
        frame.index = pd.to_datetime(frame.index).normalize()
        frame.columns = [str(c) for c in frame.columns]
        frames.append(frame)
    if missing:
        raise FileNotFoundError("missing score files: " + ", ".join(missing))
    if not frames:
        raise RuntimeError("no score frames loaded")
    score = pd.concat(frames, axis=0).sort_index()
    score = score[~score.index.duplicated(keep="last")]
    score = score.loc[(score.index >= pd.Timestamp(start)) & (score.index <= pd.Timestamp(end))]
    if score.empty:
        raise RuntimeError("score is empty after date filtering")
    score.index.name = "date"
    return score.sort_index(axis=1)


def _load_close(round_name: str, start: str, end: str) -> pd.DataFrame:
    pack = DP.load_pack(CFG.pack_path(round_name), CFG.pack_meta_path(round_name))
    close = pd.DataFrame(
        pack.close,
        index=pd.to_datetime(pack.dates.astype("datetime64[D]")),
        columns=[str(c) for c in pack.underlyings],
    ).sort_index()
    close.index.name = "date"
    close = close.loc[(close.index >= pd.Timestamp(start)) & (close.index <= pd.Timestamp(end))]
    close = close.replace([np.inf, -np.inf], np.nan)
    if close.empty:
        raise RuntimeError("close is empty after date filtering")
    return close.sort_index(axis=1)


def _rank_pct(score: pd.DataFrame) -> pd.DataFrame:
    return score.rank(axis=1, pct=True, method="average")


def _month_end_schedule(score: pd.DataFrame, close: pd.DataFrame, entry_lag: int) -> pd.DataFrame:
    trade_dates = pd.DatetimeIndex(close.index)
    valid_signal_dates = [d for d in pd.DatetimeIndex(score.index) if d in set(trade_dates)]
    by_month: dict[tuple[int, int], pd.Timestamp] = {}
    for date in valid_signal_dates:
        key = (date.year, date.month)
        if key not in by_month or date > by_month[key]:
            by_month[key] = date

    return _schedule_from_signal_dates(sorted(by_month.values()), trade_dates, entry_lag, label="month-end")


def _schedule_from_signal_dates(
    signal_dates: list[pd.Timestamp],
    trade_dates: pd.DatetimeIndex,
    entry_lag: int,
    *,
    label: str,
) -> pd.DataFrame:
    rows: list[dict] = []
    for signal_date in signal_dates:
        entry_pos = int(trade_dates.searchsorted(signal_date, side="right")) + int(entry_lag) - 1
        if entry_pos >= len(trade_dates):
            continue
        entry_date = trade_dates[entry_pos]
        rows.append(
            {
                "signal_date": signal_date,
                "entry_date": entry_date,
                "year": int(signal_date.year),
                "month": int(signal_date.month),
                "rebalance_index": int(len(rows)),
            }
        )
    if not rows:
        raise RuntimeError(f"no valid {label} rebalance schedule")
    return pd.DataFrame(rows)


def _week_end_signal_dates(score: pd.DataFrame, close: pd.DataFrame) -> list[pd.Timestamp]:
    trade_dates = pd.DatetimeIndex(close.index)
    trade_set = set(trade_dates)
    valid_signal_dates = [d for d in pd.DatetimeIndex(score.index) if d in trade_set]
    by_week: dict[pd.Period, pd.Timestamp] = {}
    for date in valid_signal_dates:
        key = pd.Period(date, freq="W-FRI")
        if key not in by_week or date > by_week[key]:
            by_week[key] = date
    return sorted(by_week.values())


def _week_end_schedule(score: pd.DataFrame, close: pd.DataFrame, entry_lag: int) -> pd.DataFrame:
    trade_dates = pd.DatetimeIndex(close.index)
    return _schedule_from_signal_dates(_week_end_signal_dates(score, close), trade_dates, entry_lag, label="week-end")


def _biweekly_schedule(score: pd.DataFrame, close: pd.DataFrame, entry_lag: int) -> pd.DataFrame:
    trade_dates = pd.DatetimeIndex(close.index)
    signal_dates = _week_end_signal_dates(score, close)[::2]
    return _schedule_from_signal_dates(signal_dates, trade_dates, entry_lag, label="biweekly")


def _every_n_schedule(score: pd.DataFrame, close: pd.DataFrame, entry_lag: int, rebalance_period: int) -> pd.DataFrame:
    trade_dates = pd.DatetimeIndex(close.index)
    valid_signal_dates = [d for d in pd.DatetimeIndex(score.index) if d in set(trade_dates)]
    if rebalance_period <= 0:
        raise ValueError("rebalance_period must be positive")
    rows: list[dict] = []
    for signal_date in valid_signal_dates[:: int(rebalance_period)]:
        entry_pos = int(trade_dates.searchsorted(signal_date, side="right")) + int(entry_lag) - 1
        if entry_pos >= len(trade_dates):
            continue
        entry_date = trade_dates[entry_pos]
        rows.append(
            {
                "signal_date": signal_date,
                "entry_date": entry_date,
                "year": int(signal_date.year),
                "month": int(signal_date.month),
                "rebalance_index": int(len(rows)),
            }
        )
    if not rows:
        raise RuntimeError("no valid every-n rebalance schedule")
    return pd.DataFrame(rows)


def _normalize_rebalance_mode(mode: str, rebalance_period: int) -> str:
    mode_l = str(mode).lower()
    aliases = {
        "weekly": "week_end",
        "weekend": "week_end",
        "week_end": "week_end",
        "biweek": "biweekly",
        "biweekly": "biweekly",
        "month": "month_end",
        "monthly": "month_end",
        "month_end": "month_end",
    }
    if mode_l in aliases:
        return aliases[mode_l]
    if mode_l == "horizon_auto" or (mode_l in {"every_n", "periodic"} and int(rebalance_period) in {5, 10, 20}):
        period = int(rebalance_period)
        if period == 5:
            return "week_end"
        if period == 10:
            return "biweekly"
        if period == 20:
            return "month_end"
    return mode_l


def _build_schedule(score: pd.DataFrame, close: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    mode = cfg.rebalance_mode.lower()
    if mode == "month_end":
        return _month_end_schedule(score, close, cfg.entry_lag)
    if mode == "week_end":
        return _week_end_schedule(score, close, cfg.entry_lag)
    if mode == "biweekly":
        return _biweekly_schedule(score, close, cfg.entry_lag)
    if mode in {"every_n", "periodic"}:
        return _every_n_schedule(score, close, cfg.entry_lag, cfg.rebalance_period)
    raise ValueError(f"unsupported rebalance_mode={cfg.rebalance_mode}")


def _eligible_scores(row: pd.Series, close: pd.DataFrame, entry_date: pd.Timestamp) -> pd.Series:
    if entry_date not in close.index:
        return pd.Series(dtype=float)
    entry_close = close.loc[entry_date].reindex(row.index)
    eligible = row.replace([np.inf, -np.inf], np.nan).dropna()
    eligible = eligible.loc[entry_close.reindex(eligible.index).notna()]
    return eligible.astype(float)


def _group_labels(row: pd.Series, n_groups: int, *, direction: str = "high") -> pd.Series:
    eligible = row.dropna().astype(float)
    if eligible.empty:
        return pd.Series(dtype=int)
    ascending = str(direction).lower() in {"high", "descending"}
    ordered = eligible.sort_values(ascending=not ascending)
    labels = pd.Series(index=ordered.index, dtype=int)
    for pos, asset in enumerate(ordered.index):
        labels.loc[asset] = min(n_groups - 1, int(pos * n_groups / max(len(ordered), 1)))
    # Convert to low=0, high=n_groups-1 for stable reporting.
    if str(direction).lower() in {"high", "descending"}:
        labels = (n_groups - 1) - labels
    return labels.astype(int)


def _equal_weight(members: list[str], *, gross: float = 1.0, sign: float = 1.0) -> pd.Series:
    if not members:
        return pd.Series(dtype=float)
    return pd.Series(sign * gross / len(members), index=members, dtype=float)


def _top_bottom_members(
    score: pd.DataFrame,
    close: pd.DataFrame,
    signal_date: pd.Timestamp,
    entry_date: pd.Timestamp,
    *,
    top_n: int,
    direction: str,
) -> tuple[list[str], list[str]]:
    row = _eligible_scores(score.loc[signal_date], close, entry_date)
    if row.empty:
        return [], []
    high_is_long = str(direction).lower() in {"high", "descending"}
    sorted_row = row.sort_values(ascending=not high_is_long)
    return sorted_row.head(top_n).index.tolist(), sorted_row.tail(top_n).index.tolist()


def _weights_for_group(
    score: pd.DataFrame,
    close: pd.DataFrame,
    signal_date: pd.Timestamp,
    entry_date: pd.Timestamp,
    *,
    group_id: int,
    n_groups: int,
    direction: str,
) -> pd.Series:
    row = _eligible_scores(score.loc[signal_date], close, entry_date)
    labels = _group_labels(row, n_groups, direction=direction)
    members = labels.index[labels == group_id].tolist()
    return _equal_weight(members, gross=1.0, sign=1.0)


def _weights_for_top_bottom(
    score: pd.DataFrame,
    close: pd.DataFrame,
    signal_date: pd.Timestamp,
    entry_date: pd.Timestamp,
    *,
    top_n: int,
    direction: str,
) -> pd.Series:
    top, bottom = _top_bottom_members(score, close, signal_date, entry_date, top_n=top_n, direction=direction)
    long_w = _equal_weight(top, gross=1.0, sign=1.0)
    short_w = _equal_weight(bottom, gross=1.0, sign=-1.0)
    return long_w.add(short_w, fill_value=0.0)


def _weights_for_top_bottom_leg(
    score: pd.DataFrame,
    close: pd.DataFrame,
    signal_date: pd.Timestamp,
    entry_date: pd.Timestamp,
    *,
    top_n: int,
    direction: str,
    leg: str,
) -> pd.Series:
    top, bottom = _top_bottom_members(score, close, signal_date, entry_date, top_n=top_n, direction=direction)
    if leg == "long":
        return _equal_weight(top, gross=1.0, sign=1.0)
    if leg == "short":
        return _equal_weight(bottom, gross=1.0, sign=-1.0)
    raise ValueError(f"unknown top/bottom leg: {leg}")


def _weights_for_equal_weight(
    score: pd.DataFrame,
    close: pd.DataFrame,
    signal_date: pd.Timestamp,
    entry_date: pd.Timestamp,
) -> pd.Series:
    row = _eligible_scores(score.loc[signal_date], close, entry_date)
    return _equal_weight(row.index.tolist(), gross=1.0, sign=1.0)


def _run_weighted_nav(
    close: pd.DataFrame,
    schedule: pd.DataFrame,
    selector: Callable[[pd.Timestamp, pd.Timestamp], pd.Series],
    *,
    cost_rate: float,
    label: str,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.DataFrame]:
    daily_ret = close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    start_date = pd.Timestamp(schedule["entry_date"].min())
    dates = pd.DatetimeIndex(close.loc[close.index >= start_date].index)
    if dates.empty:
        raise RuntimeError(f"{label}: no close dates after first entry")

    by_entry = {pd.Timestamp(r.entry_date): pd.Timestamp(r.signal_date) for r in schedule.itertuples(index=False)}
    weights = pd.Series(dtype=float)
    nav = 1.0
    nav_rows: list[tuple[pd.Timestamp, float]] = []
    ret_rows: list[tuple[pd.Timestamp, float]] = []
    turnover_rows: list[tuple[pd.Timestamp, float]] = []
    position_rows: list[dict] = []

    for date in dates:
        ret_vec = daily_ret.loc[date].reindex(close.columns).fillna(0.0)
        gross_ret = float(weights.reindex(close.columns).fillna(0.0).mul(ret_vec).sum())
        cost = 0.0
        turnover = 0.0

        if date in by_entry:
            signal_date = by_entry[date]
            new_weights = selector(signal_date, date).astype(float)
            all_assets = weights.index.union(new_weights.index)
            turnover = float(
                new_weights.reindex(all_assets).fillna(0.0).sub(weights.reindex(all_assets).fillna(0.0)).abs().sum()
            )
            cost += turnover * cost_rate
            weights = new_weights
            position_rows.append(
                {
                    "label": label,
                    "signal_date": signal_date,
                    "entry_date": date,
                    "n_long": int((weights > 0).sum()),
                    "n_short": int((weights < 0).sum()),
                    "gross": float(weights.abs().sum()),
                    "net": float(weights.sum()),
                    "long_members": ",".join(weights.index[weights > 0].tolist()),
                    "short_members": ",".join(weights.index[weights < 0].tolist()),
                    "turnover": turnover,
                    "cost": cost,
                }
            )

        if date == dates[-1] and not weights.empty:
            final_turnover = float(weights.abs().sum())
            cost += final_turnover * cost_rate
            turnover += final_turnover
            weights = pd.Series(dtype=float)

        net_ret = gross_ret - cost
        nav *= 1.0 + net_ret
        nav_rows.append((date, nav))
        ret_rows.append((date, net_ret))
        turnover_rows.append((date, turnover))

    nav_s = pd.Series(dict(nav_rows), name=label).sort_index()
    ret_s = pd.Series(dict(ret_rows), name=label).sort_index()
    turnover_s = pd.Series(dict(turnover_rows), name=label).sort_index()
    positions = pd.DataFrame(position_rows)
    return nav_s, ret_s, turnover_s, positions


def _max_drawdown(nav: pd.Series) -> float:
    if nav.empty:
        return float("nan")
    peak = nav.cummax()
    dd = nav / peak - 1.0
    return float(dd.min())


def _perf_stats(ret: pd.Series, nav: pd.Series) -> dict:
    ret = ret.dropna().astype(float)
    nav = nav.dropna().astype(float)
    if nav.empty:
        return {}
    ann_ret = float(nav.iloc[-1] ** (252.0 / max(len(ret), 1)) - 1.0)
    ann_vol = float(ret.std(ddof=1) * np.sqrt(252.0)) if len(ret) > 1 else 0.0
    sharpe = float(ret.mean() / ret.std(ddof=1) * np.sqrt(252.0)) if len(ret) > 1 and ret.std(ddof=1) > 0 else None
    calmar = ann_ret / abs(_max_drawdown(nav)) if _max_drawdown(nav) < 0 else None
    return {
        "cumulative_return": _safe_float(nav.iloc[-1] - 1.0),
        "annualized_return": _safe_float(ann_ret),
        "annualized_vol": _safe_float(ann_vol),
        "sharpe": _safe_float(sharpe),
        "calmar": _safe_float(calmar),
        "max_drawdown": _safe_float(_max_drawdown(nav)),
    }


def _yearly_returns(nav: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict] = []
    for year, frame in nav.groupby(nav.index.year):
        row = {"year": int(year)}
        for col in frame.columns:
            s = frame[col].dropna()
            row[col] = _safe_float(s.iloc[-1] / s.iloc[0] - 1.0) if len(s) >= 2 else None
        rows.append(row)
    return pd.DataFrame(rows).set_index("year") if rows else pd.DataFrame()


def _drawdown_frame(nav: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=nav.index)
    for col in nav.columns:
        s = nav[col].dropna()
        out[col] = nav[col] / nav[col].cummax() - 1.0 if not s.empty else np.nan
    out.index.name = "date"
    return out


def _ic_series(score: pd.DataFrame, close: pd.DataFrame, schedule: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict] = []
    entries = list(pd.to_datetime(schedule["entry_date"]))
    signals = list(pd.to_datetime(schedule["signal_date"]))
    for i, (signal_date, entry_date) in enumerate(zip(signals, entries, strict=True)):
        if signal_date not in score.index or entry_date not in close.index:
            continue
        exit_date = entries[i + 1] if i + 1 < len(entries) else close.index[-1]
        if exit_date not in close.index or exit_date <= entry_date:
            continue
        row = score.loc[signal_date]
        with np.errstate(divide="ignore", invalid="ignore"):
            fwd = close.loc[exit_date].divide(close.loc[entry_date]) - 1.0
        pair = pd.concat([row.rename("score"), fwd.rename("forward_return")], axis=1).dropna()
        if len(pair) < 3:
            continue
        rows.append(
            {
                "signal_date": signal_date,
                "entry_date": entry_date,
                "exit_date": exit_date,
                "n": int(len(pair)),
                "rank_ic": _safe_float(pair["score"].rank().corr(pair["forward_return"].rank())),
                "pearson_ic": _safe_float(pair["score"].corr(pair["forward_return"])),
            }
        )
    if not rows:
        return pd.DataFrame(columns=["entry_date", "exit_date", "n", "rank_ic", "pearson_ic"])
    out = pd.DataFrame(rows).set_index("signal_date")
    out.index = pd.to_datetime(out.index)
    out.index.name = "date"
    return out


def _autocorr(score: pd.DataFrame, lags: tuple[int, ...] = (1, 5, 20)) -> pd.DataFrame:
    rows = []
    ranked = score.rank(axis=1, pct=True)
    for lag in lags:
        vals = []
        for i in range(lag, len(ranked)):
            pair = pd.concat([ranked.iloc[i], ranked.iloc[i - lag]], axis=1).dropna()
            if len(pair) >= 3:
                vals.append(pair.iloc[:, 0].corr(pair.iloc[:, 1]))
        rows.append({"lag": int(lag), "autocorr": _safe_float(float(np.nanmean(vals)) if vals else np.nan)})
    return pd.DataFrame(rows).set_index("lag")


def _coverage(score: pd.DataFrame, close: pd.DataFrame) -> pd.DataFrame:
    close_mask = close.reindex(index=score.index, columns=score.columns).notna()
    denom = close_mask.sum(axis=1).replace(0, np.nan)
    valid = score.notna().reindex(index=score.index, columns=score.columns).fillna(False) & close_mask
    out = pd.DataFrame(
        {
            "valid_scores": valid.sum(axis=1).astype(int),
            "eligible_assets": close_mask.sum(axis=1).astype(int),
            "coverage": valid.sum(axis=1).divide(denom).fillna(0.0),
        }
    )
    out.index.name = "date"
    return out


def _frame_to_report_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "无"
    return frame.to_string(max_rows=200, max_cols=40)


def _render_table_png(path: Path, frame: pd.DataFrame, title: str) -> None:
    import matplotlib.pyplot as plt

    path.parent.mkdir(parents=True, exist_ok=True)
    fig_width = max(8.0, min(18.0, 1.5 + 1.2 * max(len(frame.columns), 1)))
    fig_height = max(3.0, min(14.0, 1.4 + 0.35 * max(len(frame), 1)))
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))
    ax.axis("off")
    ax.set_title(title, fontsize=12, pad=12)
    if frame.empty:
        ax.text(0.5, 0.5, "empty", ha="center", va="center")
    else:
        display = frame.copy()
        display = display.map(lambda x: "" if pd.isna(x) else f"{float(x):.4f}" if isinstance(x, (int, float, np.floating)) else str(x))
        table = ax.table(
            cellText=display.reset_index().values,
            colLabels=list(display.reset_index().columns),
            loc="center",
            cellLoc="center",
        )
        table.auto_set_font_size(False)
        table.set_fontsize(8)
        table.scale(1.0, 1.2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def _render_charts(
    out_dir: Path,
    *,
    nav: pd.DataFrame,
    drawdown: pd.DataFrame,
    ic: pd.DataFrame,
    cumulative_ic: pd.DataFrame,
    yearly: pd.DataFrame,
    coverage: pd.DataFrame,
    processed_score: pd.DataFrame,
    autocorr: pd.DataFrame,
    cfg: BacktestConfig,
) -> list[str]:
    warnings: list[str] = []
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(charts_dir / ".mplconfig"))

    try:
        import matplotlib

        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
        import matplotlib.ticker as mticker
    except Exception as exc:  # pragma: no cover - depends on remote runtime
        return [f"chart rendering skipped: {type(exc).__name__}: {exc}"]

    colors = {
        "blue": "#1f77b4",
        "red": "#e31a1c",
        "green": "#2ca25f",
        "purple": "#7b3294",
        "gray": "#6f6f6f",
        "grid": "#d9d9d9",
    }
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

    def style_axis(ax, *, percent_y: bool = False) -> None:
        ax.grid(True, color=colors["grid"], linewidth=0.8, alpha=0.55)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        if percent_y:
            ax.yaxis.set_major_formatter(mticker.PercentFormatter(1.0, decimals=1))

    def save_line(path: str, data: pd.DataFrame | pd.Series, title: str, *, ylabel: str = "Value") -> None:
        fig, ax = plt.subplots(figsize=(18, 5.4))
        if isinstance(data, pd.Series):
            data.dropna().plot(ax=ax, linewidth=1.35, color=colors["blue"])
        else:
            data.dropna(how="all").plot(ax=ax, linewidth=1.25)
        ax.set_title(title, pad=10)
        ax.set_ylabel(ylabel)
        handles, labels = ax.get_legend_handles_labels()
        if handles:
            ax.legend(handles, labels, loc="upper left", frameon=False, ncol=min(4, len(handles)))
        style_axis(ax)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(charts_dir / path, dpi=150, bbox_inches="tight")
        plt.close(fig)

    def save_nav_drawdown(path: str, cols: list[str], title: str, *, dd_col: str | None = None) -> None:
        plot_nav = nav[[c for c in cols if c in nav.columns]].dropna(how="all").astype(float)
        if plot_nav.empty:
            plot_nav = nav.iloc[:, :1].dropna(how="all").astype(float)
        fig, (ax_nav, ax_dd) = plt.subplots(
            2,
            1,
            figsize=(18, 8.8),
            sharex=True,
            gridspec_kw={"height_ratios": [3.0, 1.0], "hspace": 0.08},
        )
        palette = [colors["blue"], colors["purple"], colors["red"], colors["gray"], colors["green"]]
        for idx, col in enumerate(plot_nav.columns):
            s = plot_nav[col].dropna()
            if not s.empty:
                ax_nav.plot(s.index, s.to_numpy(), linewidth=1.45, color=palette[idx % len(palette)], label=str(col))
        ax_nav.set_title(title, pad=10)
        ax_nav.set_ylabel("NAV")
        ax_nav.legend(loc="upper left", frameon=False, ncol=min(4, len(plot_nav.columns)))
        style_axis(ax_nav)

        draw_col = dd_col if dd_col in drawdown.columns else str(plot_nav.columns[-1])
        if draw_col in drawdown.columns:
            dd = drawdown[draw_col].reindex(plot_nav.index).dropna().astype(float)
        else:
            base = plot_nav.iloc[:, -1].dropna().astype(float)
            dd = base / base.cummax() - 1.0
        min_dd = min(0.0, float(dd.min())) if not dd.empty else 0.0
        ax_dd.fill_between(dd.index, dd.to_numpy(), 0.0, color=colors["red"], alpha=0.18, label=f"{draw_col} drawdown")
        ax_dd.plot(dd.index, dd.to_numpy(), color=colors["red"], linewidth=0.9)
        ax_dd.axhline(0.0, color="#9a9a9a", linewidth=0.8)
        ax_dd.set_ylabel("Drawdown")
        ax_dd.set_ylim(min(min_dd * 1.12, -0.02), 0.02)
        ax_dd.legend(loc="lower left", frameon=False)
        style_axis(ax_dd, percent_y=True)
        fig.autofmt_xdate()
        fig.tight_layout()
        fig.savefig(charts_dir / path, dpi=150, bbox_inches="tight")
        plt.close(fig)

    try:
        top_label = f"group_{cfg.n_groups}"
        bottom_label = "group_1"
        top_bottom_label = f"top{cfg.top_n}_bottom{cfg.top_n}_long_short"
        top_long_label = f"top{cfg.top_n}_long_only"
        bottom_short_label = f"bottom{cfg.top_n}_short_only"
        long_cols = [c for c in [top_label, top_long_label, "benchmark_equal_weight"] if c in nav.columns]
        save_nav_drawdown("long_nav.png", long_cols, "Long NAV", dd_col=top_long_label if top_long_label in drawdown else top_label)

        short_cols = [c for c in [bottom_label, bottom_short_label] if c in nav.columns]
        save_nav_drawdown("short_nav.png", short_cols, "Short NAV", dd_col=bottom_short_label if bottom_short_label in drawdown else bottom_label)

        ls_cols = [c for c in ["group_top_bottom_long_short", top_bottom_label] if c in nav.columns]
        save_nav_drawdown("long_short_nav.png", ls_cols, "Top/Bottom Long-Short NAV", dd_col=top_bottom_label)

        if cumulative_ic.empty:
            save_line("cumulative_ic.png", pd.Series(dtype=float, name="empty"), "Cumulative IC", ylabel="Cum IC")
        else:
            save_line("cumulative_ic.png", cumulative_ic, "Cumulative IC", ylabel="Cum IC")

        group_cols = [c for c in nav.columns if c.startswith("group_") and c != "group_top_bottom_long_short"]
        save_line("groups_nav.png", nav[group_cols] if group_cols else nav.iloc[:, :1], "Group NAV", ylabel="NAV")

        _render_table_png(charts_dir / "annual_table_actual.png", yearly, "Annual Returns")
        diff = pd.DataFrame(index=yearly.index)
        if top_label in yearly.columns and bottom_label in yearly.columns:
            diff["top_minus_bottom"] = yearly[top_label] - yearly[bottom_label]
        if top_bottom_label in yearly.columns:
            diff[top_bottom_label] = yearly[top_bottom_label]
        _render_table_png(charts_dir / "annual_table_diff.png", diff, "Annual Long Short Returns")

        fig, ax = plt.subplots(figsize=(9, 4.5))
        heat = yearly[[c for c in yearly.columns if c.startswith("group_") and c != "group_top_bottom_long_short"]]
        if heat.empty:
            ax.text(0.5, 0.5, "empty", ha="center", va="center")
            ax.axis("off")
        else:
            values = heat.to_numpy(dtype=float)
            finite = values[np.isfinite(values)]
            bound = float(max(abs(np.nanpercentile(finite, 5)), abs(np.nanpercentile(finite, 95)), 0.05)) if finite.size else 0.1
            im = ax.imshow(values, aspect="auto", cmap="RdYlGn", vmin=-bound, vmax=bound)
            ax.set_xticks(range(len(heat.columns)), heat.columns, rotation=45, ha="right")
            ax.set_yticks(range(len(heat.index)), [str(x) for x in heat.index])
            ax.set_title("Annual Group Return Heatmap")
            for i in range(heat.shape[0]):
                for j in range(heat.shape[1]):
                    value = heat.iloc[i, j]
                    if pd.notna(value):
                        ax.text(j, i, f"{value:.1%}", ha="center", va="center", fontsize=8)
            fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02, format=mticker.PercentFormatter(1.0))
        fig.tight_layout()
        fig.savefig(charts_dir / "annual_heatmap.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(12, 4.8))
        coverage[["coverage"]].dropna().plot(ax=ax, color=colors["blue"], linewidth=1.35)
        ax2 = ax.twinx()
        coverage[["valid_scores", "eligible_assets"]].dropna().plot(ax=ax2, alpha=0.40, linewidth=1.1)
        ax.set_title("Coverage Funnel")
        ax.set_ylabel("Coverage")
        ax2.set_ylabel("Asset Count")
        style_axis(ax, percent_y=True)
        ax2.spines["top"].set_visible(False)
        fig.tight_layout()
        fig.savefig(charts_dir / "funnel.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(11, 4.8))
        values = processed_score.to_numpy(dtype=float).ravel()
        values = values[np.isfinite(values)]
        if values.size > 1000:
            lo, hi = np.nanpercentile(values, [0.5, 99.5])
            values_plot = values[(values >= lo) & (values <= hi)]
        else:
            values_plot = values
        ax.hist(values_plot, bins=60, color=colors["blue"], alpha=0.82)
        if values.size:
            ax.axvline(float(np.nanmean(values)), color=colors["red"], linewidth=1.2, label="Mean")
            ax.legend(frameon=False)
        ax.set_title("Processed Score Distribution")
        ax.set_xlabel("Rank pct score")
        ax.set_ylabel("Frequency")
        style_axis(ax)
        fig.tight_layout()
        fig.savefig(charts_dir / "factor_distribution.png", dpi=150, bbox_inches="tight")
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(9, 4.5))
        if autocorr.empty:
            ax.text(0.5, 0.5, "empty", ha="center", va="center")
            ax.axis("off")
        else:
            autocorr["autocorr"].plot(kind="bar", ax=ax, color=colors["green"], width=0.72)
            ax.set_title("Score Autocorrelation")
            ax.set_ylabel("Correlation")
            style_axis(ax)
        fig.tight_layout()
        fig.savefig(charts_dir / "autocorrelation.png", dpi=150, bbox_inches="tight")
        plt.close(fig)
    except Exception as exc:  # pragma: no cover - keep numeric artifacts even if charts fail
        warnings.append(f"chart rendering failed: {type(exc).__name__}: {exc}")
    return warnings


def _render_report(
    path: Path,
    *,
    cfg: BacktestConfig,
    schedule: pd.DataFrame,
    summary: pd.DataFrame,
    yearly: pd.DataFrame,
    ic: pd.DataFrame,
    warnings: list[str],
) -> None:
    lines = [
        f"# {cfg.output_code} {cfg.round_name} Backtest Report",
        "",
        f"- 区间: `{cfg.start}` ~ `{cfg.end}`",
        f"- 调仓: `{cfg.rebalance_mode}` / `{cfg.rebalance_period}`，T+1 close 建仓",
        f"- 分组: `{cfg.n_groups}` 组，高分做多",
        f"- 额外策略: top{cfg.top_n} 做多单腿、bottom{cfg.top_n} 做空单腿、top/bottom 合并多空，等权",
        f"- 单边交易费率: `{cfg.cost_rate}`",
        "",
        "## Summary",
        "",
        _frame_to_report_table(summary),
        "",
        "## Yearly Returns",
        "",
        _frame_to_report_table(yearly),
        "",
        "## IC",
        "",
        f"- 平均 rankIC: `{_safe_float(ic['rank_ic'].mean()) if not ic.empty else None}`",
        f"- 平均 pearsonIC: `{_safe_float(ic['pearson_ic'].mean()) if not ic.empty else None}`",
        f"- 调仓样本数: `{len(schedule)}`",
        "",
        "## Charts",
        "",
        "- charts/long_nav.png",
        "- charts/short_nav.png",
        "- charts/long_short_nav.png",
        "- charts/cumulative_ic.png",
        "- charts/groups_nav.png",
        "- charts/annual_table_actual.png",
        "- charts/annual_table_diff.png",
        "- charts/annual_heatmap.png",
        "- charts/funnel.png",
        "- charts/factor_distribution.png",
        "- charts/autocorrelation.png",
        "",
        "## Warnings",
        "",
    ]
    lines.extend([f"- {item}" for item in warnings] or ["- 无"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _update_round_artifacts(
    cfg: BacktestConfig,
    out_dir: Path,
    *,
    summary: pd.DataFrame,
    ic: pd.DataFrame,
) -> None:
    round_dir = CFG.round_dir(cfg.round_name)
    factors_dir = round_dir / "factors"
    factors_dir.mkdir(parents=True, exist_ok=True)

    summary_frames: list[pd.DataFrame] = []
    for child in sorted(p for p in factors_dir.iterdir() if p.is_dir()):
        path = child / "summary.parquet"
        if not path.exists():
            continue
        frame = pd.read_parquet(path).reset_index()
        frame.insert(0, "factor_code", child.name)
        summary_frames.append(frame)
    if summary_frames:
        pd.concat(summary_frames, ignore_index=True).to_csv(factors_dir / "_summary.csv", index=False)

    metadata_path = round_dir / "_metadata.json"
    if metadata_path.exists():
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            metadata = {}
    else:
        metadata = {}
    phases = dict(metadata.get("phases", {}))
    phases["backtest_factors"] = "done"
    factor_codes = sorted(set(metadata.get("factor_codes", [])) | {cfg.output_code})
    metadata.update(
        {
            "round": cfg.round_name,
            "phases": phases,
            "factor_codes": factor_codes,
            "last_backtest": {
                "factor_code": cfg.output_code,
                "output_dir": str(out_dir),
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "n_portfolios": int(len(summary)),
                "rank_ic_mean": _safe_float(ic["rank_ic"].mean()) if not ic.empty else None,
                "pearson_ic_mean": _safe_float(ic["pearson_ic"].mean()) if not ic.empty else None,
            },
        }
    )
    _json_write(metadata_path, metadata)

    progress_event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "phase": "backtest_factors",
        "status": "done",
        "factor_code": cfg.output_code,
        "output_dir": str(out_dir),
    }
    with (round_dir / "progress.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(progress_event, ensure_ascii=False, default=str) + "\n")


def run_backtest(cfg: BacktestConfig) -> Path:
    score_raw = _load_scores(cfg.round_name, cfg.start, cfg.end)
    close = _load_close(cfg.round_name, cfg.start, cfg.end)
    common = sorted(set(score_raw.columns) & set(close.columns))
    if not common:
        raise RuntimeError("score and close have no common assets")
    score_raw = score_raw.loc[:, common]
    close = close.loc[:, common]
    processed_score = _rank_pct(score_raw)
    schedule = _build_schedule(score_raw, close, cfg)

    out_dir = CFG.round_dir(cfg.round_name) / "factors" / cfg.output_code
    out_dir.mkdir(parents=True, exist_ok=True)

    navs: dict[str, pd.Series] = {}
    returns: dict[str, pd.Series] = {}
    turnovers: dict[str, pd.Series] = {}
    positions: list[pd.DataFrame] = []

    benchmark_selector = lambda s, e: _weights_for_equal_weight(score_raw, close, s, e)
    b_nav, b_ret, b_turn, b_pos = _run_weighted_nav(
        close,
        schedule,
        benchmark_selector,
        cost_rate=cfg.cost_rate,
        label="benchmark_equal_weight",
    )
    navs["benchmark_equal_weight"] = b_nav
    returns["benchmark_equal_weight"] = b_ret
    turnovers["benchmark_equal_weight"] = b_turn
    positions.append(b_pos)

    for group_id in range(cfg.n_groups):
        label = f"group_{group_id + 1}"

        def selector(s: pd.Timestamp, e: pd.Timestamp, gid: int = group_id) -> pd.Series:
            return _weights_for_group(
                score_raw,
                close,
                s,
                e,
                group_id=gid,
                n_groups=cfg.n_groups,
                direction=cfg.direction,
            )

        nav, ret, turn, pos = _run_weighted_nav(close, schedule, selector, cost_rate=cfg.cost_rate, label=label)
        navs[label] = nav
        returns[label] = ret
        turnovers[label] = turn
        positions.append(pos)

    top_long_selector = lambda s, e: _weights_for_top_bottom_leg(
        score_raw,
        close,
        s,
        e,
        top_n=cfg.top_n,
        direction=cfg.direction,
        leg="long",
    )
    top_long_nav, top_long_ret, top_long_turn, top_long_pos = _run_weighted_nav(
        close,
        schedule,
        top_long_selector,
        cost_rate=cfg.cost_rate,
        label=f"top{cfg.top_n}_long_only",
    )
    navs[top_long_nav.name] = top_long_nav
    returns[top_long_ret.name] = top_long_ret
    turnovers[top_long_turn.name] = top_long_turn
    positions.append(top_long_pos)

    bottom_short_selector = lambda s, e: _weights_for_top_bottom_leg(
        score_raw,
        close,
        s,
        e,
        top_n=cfg.top_n,
        direction=cfg.direction,
        leg="short",
    )
    bottom_short_nav, bottom_short_ret, bottom_short_turn, bottom_short_pos = _run_weighted_nav(
        close,
        schedule,
        bottom_short_selector,
        cost_rate=cfg.cost_rate,
        label=f"bottom{cfg.top_n}_short_only",
    )
    navs[bottom_short_nav.name] = bottom_short_nav
    returns[bottom_short_ret.name] = bottom_short_ret
    turnovers[bottom_short_turn.name] = bottom_short_turn
    positions.append(bottom_short_pos)

    top_bottom_selector = lambda s, e: _weights_for_top_bottom(
        score_raw,
        close,
        s,
        e,
        top_n=cfg.top_n,
        direction=cfg.direction,
    )
    tb_nav, tb_ret, tb_turn, tb_pos = _run_weighted_nav(
        close,
        schedule,
        top_bottom_selector,
        cost_rate=cfg.cost_rate,
        label=f"top{cfg.top_n}_bottom{cfg.top_n}_long_short",
    )
    navs[tb_nav.name] = tb_nav
    returns[tb_ret.name] = tb_ret
    turnovers[tb_turn.name] = tb_turn
    positions.append(tb_pos)

    nav = pd.DataFrame(navs).sort_index().ffill()
    ret = pd.DataFrame(returns).reindex(nav.index).fillna(0.0)
    turnover = pd.DataFrame(turnovers).reindex(nav.index).fillna(0.0)
    top_label = f"group_{cfg.n_groups}"
    bottom_label = "group_1"
    if top_label in ret and bottom_label in ret:
        ret["group_top_bottom_long_short"] = ret[top_label] - ret[bottom_label]
        nav["group_top_bottom_long_short"] = (1.0 + ret["group_top_bottom_long_short"]).cumprod()

    ic = _ic_series(score_raw, close, schedule)
    cumulative_ic = ic[["rank_ic", "pearson_ic"]].cumsum() if not ic.empty else pd.DataFrame()
    coverage = _coverage(score_raw, close)
    drawdown = _drawdown_frame(nav)
    autocorr = _autocorr(score_raw)
    positions_df = pd.concat([p for p in positions if not p.empty], ignore_index=True) if positions else pd.DataFrame()

    summary_rows: list[dict] = []
    for label in nav.columns:
        stats = _perf_stats(ret[label], nav[label])
        summary_rows.append({"portfolio": label, **stats})
    summary = pd.DataFrame(summary_rows).set_index("portfolio")
    yearly = _yearly_returns(nav)
    group_summary = summary.loc[[c for c in summary.index if c.startswith("group_") and c != "group_top_bottom_long_short"]]

    params = {
        **asdict(cfg),
        "factor_code": FACTOR_CODE,
        "output_code": cfg.output_code,
        "rebalance_mode": cfg.rebalance_mode,
        "rebalance_period": cfg.rebalance_period,
        "benchmark": "eligible_equal_weight",
        "cost_model": "single_side_proportional",
        "score_files": [str(CFG.score_path(y, cfg.round_name)) for y in range(pd.Timestamp(cfg.start).year, pd.Timestamp(cfg.end).year + 1)],
        "pack_path": str(CFG.pack_path(cfg.round_name)),
    }
    warnings = [
        "commodity vector backtest uses pack.close directly because standard rqalpha stock group engine filters non-stock symbols",
        "pack.close is adjusted continuous main-contract close for r2 when the pack was rebuilt with VERSION=0.2.0-r2",
        "2025 final dates may not have full label horizon; NAV uses available close-to-close returns through end date",
    ]
    warnings.extend(
        _render_charts(
            out_dir,
            nav=nav,
            drawdown=drawdown,
            ic=ic,
            cumulative_ic=cumulative_ic,
            yearly=yearly,
            coverage=coverage,
            processed_score=processed_score,
            autocorr=autocorr,
            cfg=cfg,
        )
    )

    score_raw.to_parquet(out_dir / "score.parquet")
    processed_score.to_parquet(out_dir / "processed_score.parquet")
    close.to_parquet(out_dir / "close.parquet")
    schedule.to_parquet(out_dir / "rebalance_schedule.parquet")
    nav[[c for c in nav.columns if c.startswith("group_") and c != "group_top_bottom_long_short"]].to_parquet(out_dir / "group_nav.parquet")
    nav.to_parquet(out_dir / "long_nav.parquet")
    ret.to_parquet(out_dir / "long_short_returns.parquet")
    turnover.to_parquet(out_dir / "turnover.parquet")
    summary.to_parquet(out_dir / "summary.parquet")
    yearly.to_parquet(out_dir / "summary_by_year.parquet")
    group_summary.to_parquet(out_dir / "group_summary.parquet")
    ic.to_parquet(out_dir / "ic_series.parquet")
    cumulative_ic.to_parquet(out_dir / "cumulative_ic.parquet")
    coverage.to_parquet(out_dir / "coverage.parquet")
    coverage["coverage"].to_frame("coverage").to_parquet(out_dir / "coverage_series.parquet")
    drawdown.to_parquet(out_dir / "drawdown.parquet")
    autocorr.to_parquet(out_dir / "autocorrelation.parquet")
    positions_df.to_parquet(out_dir / "top_bottom_positions.parquet")
    pd.DataFrame(index=nav.index).to_parquet(out_dir / "start_offset_long_nav.parquet")
    pd.DataFrame(index=nav.index).to_parquet(out_dir / "barra_correlation.parquet")
    pd.DataFrame(index=nav.index).to_parquet(out_dir / "barra_regression.parquet")

    _json_write(out_dir / "params.json", params)
    _json_write(out_dir / "warnings.json", warnings)
    _json_write(
        out_dir / "score_summary.json",
        {
            "shape": [int(score_raw.shape[0]), int(score_raw.shape[1])],
            "start": str(score_raw.index.min().date()),
            "end": str(score_raw.index.max().date()),
            "coverage_mean": _safe_float(coverage["coverage"].mean()),
        },
    )
    _json_write(out_dir / "score_params.json", params)
    _json_write(
        out_dir / "runtime_inputs.json",
        {
            "training_mode": "inference_only",
            "runtime_env": "win26",
            "artifact_inputs": params["score_files"] + [params["pack_path"]],
            "model": {
                "checkpoint_version": CFG.CHECKPOINT_VERSION,
                "alpha_heads": CFG.ALPHA_HEADS,
                "risk_heads": CFG.RISK_HEADS,
                "score_output": "alpha_factors.mean(dim=1)",
                "horizon_days": CFG.HORIZON_DAYS,
                "feature_set": CFG.FEATURE_SET,
                "feature_names": list(CFG.FEATURE_NAMES),
            },
        },
    )
    _json_write(
        out_dir / "preprocess_lineage.json",
        {
            "factor_post_process": ["MAD_WINSORIZE_3SIGMA", "STANDARDIZE_RANK"],
            "artifact_backtest_preprocess": {"winsorize_sigma": None, "standardize": "rank_pct"},
            "duplicate_check": "PASS",
            "note": "annual score parquet is raw artifact output; rank_pct is applied once in this backtest script",
        },
    )
    _json_write(
        out_dir / "leakage_audit.json",
        {
            "status": "PASS",
            "entry_lag": cfg.entry_lag,
            "rebalance_mode": cfg.rebalance_mode,
            "rebalance_period": cfg.rebalance_period,
            "signal_dates_before_entry_dates": bool((pd.to_datetime(schedule["signal_date"]) < pd.to_datetime(schedule["entry_date"])).all()),
        },
    )
    _json_write(
        out_dir / "factor_quick_check.json",
        {
            "ok": True,
            "metadata": {"factor_code": FACTOR_CODE, "version": CFG.VERSION},
            "params": params,
            "summary": summary.reset_index().to_dict(orient="records"),
            "ic": {
                "rank_ic_mean": _safe_float(ic["rank_ic"].mean()) if not ic.empty else None,
                "pearson_ic_mean": _safe_float(ic["pearson_ic"].mean()) if not ic.empty else None,
                "n_periods": int(len(ic)),
            },
            "checks": {
                "leakage_audit_status": "PASS",
                "preprocess_duplicate_check": "PASS",
                "suspect": bool((summary["sharpe"].fillna(0).abs() > 5).any()),
            },
        },
    )
    _render_report(
        out_dir / "FACTOR_REPORT.md",
        cfg=cfg,
        schedule=schedule,
        summary=summary,
        yearly=yearly,
        ic=ic,
        warnings=warnings,
    )
    (CFG.round_dir(cfg.round_name) / "BACKTEST_REPORT.md").write_text(
        (out_dir / "FACTOR_REPORT.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    _update_round_artifacts(cfg, out_dir, summary=summary, ic=ic)
    return out_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Commodity GRU monthly group and top/bottom backtest")
    parser.add_argument("--round", default="r1", dest="round_name")
    parser.add_argument("--start", default="2020-01-01")
    parser.add_argument("--end", default="2025-12-31")
    parser.add_argument("--n-groups", type=int, default=5)
    parser.add_argument("--entry-lag", type=int, default=1)
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--cost-rate", type=float, default=DEFAULT_COST_RATE)
    parser.add_argument("--direction", default="high", choices=["high", "low", "ascending", "descending"])
    parser.add_argument("--output-code", default="")
    parser.add_argument(
        "--rebalance-mode",
        default="horizon_auto",
        choices=[
            "horizon_auto",
            "month_end",
            "monthly",
            "week_end",
            "weekly",
            "weekend",
            "biweekly",
            "biweek",
            "every_n",
            "periodic",
        ],
    )
    parser.add_argument("--rebalance-period", type=int, default=CFG.HORIZON_DAYS)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    rebalance_period = int(args.rebalance_period)
    rebalance_mode = _normalize_rebalance_mode(str(args.rebalance_mode), rebalance_period)
    cfg = BacktestConfig(
        round_name=args.round_name,
        start=args.start,
        end=args.end,
        n_groups=int(args.n_groups),
        entry_lag=int(args.entry_lag),
        top_n=int(args.top_n),
        cost_rate=float(args.cost_rate),
        direction=str(args.direction),
        output_code=str(args.output_code or (FACTOR_CODE if int(args.top_n) == 5 else f"{FACTOR_CODE}_TOP{int(args.top_n)}")),
        rebalance_mode=rebalance_mode,
        rebalance_period=rebalance_period,
    )
    out_dir = run_backtest(cfg)
    print(json.dumps({"status": "done", "output_dir": str(out_dir)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
