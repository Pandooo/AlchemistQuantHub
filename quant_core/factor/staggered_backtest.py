"""Staggered low-frequency evaluation for dense factor scores.

This module handles the common case where a factor score is produced daily,
while the report strategy rebalances every N trading days.  The portfolio
simulation splits daily signals into N offset sub-strategies and equal-weights
their NAVs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from quant_core.factor.forward_returns import compute_forward_returns


@dataclass(frozen=True)
class StaggeredBacktestResult:
    returns: pd.DataFrame
    group_returns: pd.DataFrame
    coverage: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


def factor_signal_date_sequences(score_dates, trade_dates, horizon: int) -> list[pd.DatetimeIndex]:
    """Split dense daily scores into horizon-spaced offset sequences."""

    dates = pd.DatetimeIndex(score_dates).drop_duplicates().sort_values()
    calendar = pd.DatetimeIndex(trade_dates).drop_duplicates().sort_values()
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


def average_nav_frames(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Equal-weight NAV frames after forward-filling inactive sub-strategies."""

    if not frames:
        return pd.DataFrame()
    union = frames[0].index
    for frame in frames[1:]:
        union = union.union(frame.index)
    union = pd.DatetimeIndex(union).sort_values()
    aligned = [frame.reindex(union).ffill().fillna(1.0) for frame in frames]
    return sum(aligned) / len(aligned)


def group_labels(row: pd.Series, groups: int) -> pd.Series:
    valid = row.dropna()
    if len(valid) < groups:
        return pd.Series(dtype="float64")
    ranks = valid.rank(method="first")
    return pd.qcut(ranks, q=groups, labels=False).astype(int)


def _mask_like(frame: pd.DataFrame, index: pd.Index, columns: pd.Index, default: bool) -> pd.DataFrame:
    if frame is None:
        return pd.DataFrame(default, index=index, columns=columns, dtype=bool)
    aligned = frame.reindex(index=index, columns=columns)
    values = np.where(aligned.notna().to_numpy(), aligned.to_numpy(), default)
    return pd.DataFrame(values, index=aligned.index, columns=aligned.columns).astype(bool)


def coverage_frame(
    score: pd.DataFrame,
    tradeable: pd.DataFrame,
    *,
    target_universe: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Coverage over target universe, plus full-market diagnostic coverage.

    ``target_coverage`` is the business metric for a factor whose intended
    universe is narrower than all tradable stocks.  ``market_coverage`` is kept
    as a diagnostic to show how much of the broader tradable market the score
    happens to cover.
    """

    tradeable_on_score = _mask_like(tradeable, score.index, score.columns, default=False)
    if target_universe is None:
        target_mask = pd.DataFrame(True, index=score.index, columns=score.columns, dtype=bool)
    else:
        target_mask = _mask_like(target_universe, score.index, score.columns, default=False)

    target_tradeable = tradeable_on_score & target_mask
    market_denom = tradeable_on_score.sum(axis=1).replace(0, np.nan)
    target_denom = target_tradeable.sum(axis=1).replace(0, np.nan)
    market_numer = (score.notna() & tradeable_on_score).sum(axis=1)
    target_numer = (score.notna() & target_tradeable).sum(axis=1)

    data = {
        "target_coverage": (target_numer / target_denom).fillna(0.0).clip(0, 1).astype("float64"),
    }
    if target_universe is not None:
        data["market_coverage"] = (
            (market_numer / market_denom).fillna(0.0).clip(0, 1).astype("float64")
        )
    return pd.DataFrame(data, index=score.index)


def build_staggered_backtest(
    score: pd.DataFrame,
    adj_close: pd.DataFrame,
    *,
    horizon: int,
    groups: int,
    tradeable: pd.DataFrame,
    target_universe: pd.DataFrame | None = None,
) -> StaggeredBacktestResult:
    """Build N-offset NAVs for dense daily scores and N-day rebalance cadence."""

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    if not common_cols:
        raise ValueError("score and adjusted close have no common symbols")
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    tradeable = _mask_like(tradeable, adj_close.index, pd.Index(common_cols), default=False)
    target_mask = _mask_like(target_universe, adj_close.index, pd.Index(common_cols), default=True)

    daily_returns = adj_close.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
    trade_dates = pd.DatetimeIndex(adj_close.index)
    score_dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    score_dates = score_dates[(score_dates >= trade_dates.min()) & (score_dates <= trade_dates.max())]

    warnings: list[str] = []
    signal_sequences = factor_signal_date_sequences(score_dates, trade_dates, horizon)
    if len(signal_sequences) > 1:
        warnings.append(
            f"日频 score 按 {len(signal_sequences)} 个起点构建 {int(horizon)} 日调仓策略，并对净值等权平均"
        )
    if target_universe is not None:
        warnings.append("覆盖率按目标 universe 计算；全市场可交易覆盖率仅作外推诊断")

    def build_single_start(sequence: pd.DatetimeIndex) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        long_parts: list[pd.Series] = []
        bench_parts: list[pd.Series] = []
        bottom_parts: list[pd.Series] = []
        group_parts: list[pd.DataFrame] = []

        for i, factor_date in enumerate(sequence):
            if factor_date not in score.index:
                continue
            row = score.loc[factor_date]
            entry_pos = int(trade_dates.searchsorted(factor_date, side="right"))
            if entry_pos + 1 >= len(trade_dates):
                continue
            entry_date = trade_dates[entry_pos]
            if factor_date not in tradeable.index or entry_date not in tradeable.index:
                continue
            eligible = tradeable.loc[factor_date].reindex(row.index).fillna(False)
            eligible &= tradeable.loc[entry_date].reindex(row.index).fillna(False)
            eligible &= target_mask.loc[factor_date].reindex(row.index).fillna(False)
            labels = group_labels(row.where(eligible), groups)
            if labels.empty:
                continue

            next_entry_pos = len(trade_dates) - 1
            if i + 1 < len(sequence):
                next_entry_pos = int(trade_dates.searchsorted(sequence[i + 1], side="right"))
            exit_pos = min(entry_pos + int(horizon), next_entry_pos)
            if exit_pos <= entry_pos:
                continue
            period_index = trade_dates[entry_pos + 1 : exit_pos + 1]
            if len(period_index) == 0:
                continue

            period_ret = daily_returns.loc[period_index, labels.index]
            top_id = int(labels.max())
            bottom_id = int(labels.min())
            top_cols = labels.index[labels == top_id].tolist()
            bottom_cols = labels.index[labels == bottom_id].tolist()
            long_parts.append(period_ret[top_cols].mean(axis=1))
            bench_parts.append(period_ret.mean(axis=1))
            bottom_parts.append(period_ret[bottom_cols].mean(axis=1))

            gdf = pd.DataFrame(index=period_index)
            for g in range(groups):
                cols = labels.index[labels == g].tolist()
                gdf[g] = period_ret[cols].mean(axis=1) if cols else pd.NA
            group_parts.append(gdf)

        if not long_parts:
            return None

        def merge_series(parts: list[pd.Series]) -> pd.Series:
            merged = pd.concat(parts).sort_index()
            merged = merged[~merged.index.duplicated(keep="last")]
            daily_index = trade_dates[(trade_dates >= merged.index.min()) & (trade_dates <= merged.index.max())]
            return merged.reindex(daily_index).fillna(0.0)

        long_ret = merge_series(long_parts)
        bench_ret = merge_series(bench_parts)
        bottom_ret = merge_series(bottom_parts)
        group_ret = pd.concat(group_parts).sort_index()
        group_ret = group_ret[~group_ret.index.duplicated(keep="last")]
        group_ret = group_ret.reindex(long_ret.index).fillna(0.0)

        returns = pd.DataFrame(
            {
                "long": long_ret,
                "benchmark": bench_ret.reindex(long_ret.index).fillna(0.0),
                "excess": (long_ret - bench_ret.reindex(long_ret.index)).fillna(0.0),
                "long_short": (long_ret - bottom_ret.reindex(long_ret.index)).fillna(0.0),
            }
        )
        return returns, group_ret.reindex(index=returns.index)

    nav_frames: list[pd.DataFrame] = []
    group_nav_frames: list[pd.DataFrame] = []
    for sequence in signal_sequences:
        single = build_single_start(sequence)
        if single is None:
            continue
        single_returns, single_group_returns = single
        single_nav = pd.DataFrame(index=single_returns.index)
        single_nav["long_nav"] = (1.0 + single_returns["long"].fillna(0.0)).cumprod()
        single_nav["benchmark_nav"] = (1.0 + single_returns["benchmark"].fillna(0.0)).cumprod()
        single_nav["excess_nav"] = (1.0 + single_returns["excess"].fillna(0.0)).cumprod()
        single_nav["long_short_nav"] = (1.0 + single_returns["long_short"].fillna(0.0)).cumprod()
        nav_frames.append(single_nav)
        group_nav_frames.append((1.0 + single_group_returns.fillna(0.0)).cumprod())

    if not nav_frames:
        valid_pct = score.notna().any(axis=1).mean() * 100
        raise ValueError(
            "cannot build staggered factor returns: "
            f"valid score rows={valid_pct:.1f}%, signal_dates={len(score_dates)}, groups={groups}"
        )

    avg_nav = average_nav_frames(nav_frames)
    returns = pd.DataFrame(
        {
            "long": avg_nav["long_nav"].pct_change(fill_method=None).fillna(0.0),
            "benchmark": avg_nav["benchmark_nav"].pct_change(fill_method=None).fillna(0.0),
            "excess": avg_nav["excess_nav"].pct_change(fill_method=None).fillna(0.0),
            "long_short": avg_nav["long_short_nav"].pct_change(fill_method=None).fillna(0.0),
        },
        index=avg_nav.index,
    )
    avg_group_nav = average_nav_frames(group_nav_frames)
    group_ret = avg_group_nav.pct_change(fill_method=None).fillna(0.0).reindex(index=returns.index)
    coverage = coverage_frame(score, tradeable, target_universe=target_universe)
    return StaggeredBacktestResult(returns=returns, group_returns=group_ret, coverage=coverage, warnings=warnings)


def rank_ic_series(
    score: pd.DataFrame,
    adj_close: pd.DataFrame,
    *,
    horizon: int,
    tradeable: pd.DataFrame | None = None,
    target_universe: pd.DataFrame | None = None,
    entry_lag: int = 1,
) -> pd.DataFrame:
    """RankIC series on actual score dates, filtered by the target universe."""

    common_cols = sorted(set(score.columns) & set(adj_close.columns))
    score = score.loc[:, common_cols].sort_index()
    adj_close = adj_close.loc[:, common_cols].sort_index()
    tradeable_mask = _mask_like(tradeable, adj_close.index, pd.Index(common_cols), default=True)
    target_mask = _mask_like(target_universe, adj_close.index, pd.Index(common_cols), default=True)
    fwd = compute_forward_returns(adj_close, [horizon], entry_lag=entry_lag)[horizon]
    dates = pd.DatetimeIndex(score.index[score.notna().any(axis=1)])
    dates = dates[(dates >= adj_close.index.min()) & (dates <= adj_close.index.max())]
    values: list[float | None] = []
    for dt in dates:
        s = score.loc[dt]
        r = fwd.loc[dt] if dt in fwd.index else None
        if r is None:
            values.append(None)
            continue
        valid = s.notna() & r.notna()
        if dt in tradeable_mask.index:
            valid &= tradeable_mask.loc[dt]
            entry_pos = int(adj_close.index.searchsorted(dt, side="right"))
            if entry_pos < len(adj_close.index):
                valid &= tradeable_mask.loc[adj_close.index[entry_pos]]
        if dt in target_mask.index:
            valid &= target_mask.loc[dt]
        if valid.sum() < 10:
            values.append(None)
        else:
            values.append(float(s[valid].corr(r[valid], method="spearman")))
    return pd.DataFrame({f"ic_{horizon}d": values}, index=dates)
