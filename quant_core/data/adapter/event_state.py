"""Utilities for sparse event intervals that define point-in-time states.

The canonical use case is an OTV raw table where each row is a state interval:
``symbol`` enters a state on ``start_col`` and leaves it on ``end_col``.  The
matrix representation should be an event-date complete state snapshot: every
event row describes the full cross-sectional state, and NaN means explicitly
"not active / unknown" at that event date.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np
import pandas as pd


def _datetime_index_ns(values: Any, *, name: str | None = None) -> pd.DatetimeIndex:
    """Normalize pandas/Arrow timestamp units before merge/search operations."""
    idx = pd.DatetimeIndex(pd.to_datetime(values))
    if idx.dtype != "datetime64[ns]":
        idx = idx.astype("datetime64[ns]")
    if name is not None:
        idx = idx.rename(name)
    return idx


def build_event_state_snapshots(
    raw_df: pd.DataFrame,
    *,
    symbol_col: str,
    start_col: str,
    end_col: str,
    value_col: str,
    priority_col: str | None = None,
    priority_map: dict[Any, int] | None = None,
    sort_cols: Sequence[str] | None = None,
    symbols: Iterable[Any] | None = None,
    dtype: str | np.dtype | None = "float32",
) -> pd.DataFrame:
    """Build event-date complete state snapshots from half-open intervals.

    Each raw row is interpreted as ``[start_col, end_col)``.  At every start or
    end event date, the output row contains the latest active state for every
    symbol.  If a symbol has no active interval, its value is NaN in that row.
    """

    required = {symbol_col, start_col, end_col, value_col}
    if priority_col is not None:
        required.add(priority_col)
    missing = required - set(raw_df.columns)
    if missing:
        raise ValueError(
            f"build_event_state_snapshots: missing columns {sorted(missing)}"
        )

    intervals = raw_df[list(required)].copy()
    intervals["_start"] = pd.to_datetime(intervals[start_col], errors="coerce").dt.normalize()
    intervals["_end"] = pd.to_datetime(intervals[end_col], errors="coerce").dt.normalize()
    intervals["_symbol"] = intervals[symbol_col].astype(str)
    intervals["_value"] = intervals[value_col]
    intervals = intervals.dropna(subset=["_start", "_symbol", "_value"]).reset_index(drop=True)
    intervals["_row_id"] = intervals.index.astype("int64")

    if priority_col is None:
        intervals["_priority"] = 0
    elif priority_map is None:
        intervals["_priority"] = pd.to_numeric(
            intervals[priority_col], errors="coerce"
        ).fillna(0)
    else:
        intervals["_priority"] = intervals[priority_col].map(priority_map).fillna(0)

    symbols_idx = (
        pd.Index([str(v) for v in symbols], name=symbol_col)
        if symbols is not None
        else pd.Index(sorted(intervals["_symbol"].unique()), name=symbol_col)
    )

    if intervals.empty:
        return pd.DataFrame(columns=symbols_idx, dtype=dtype)

    start_events = intervals[["_start", "_row_id"]].rename(
        columns={"_start": "event_date"}
    )
    end_events = (
        intervals.loc[intervals["_end"].notna(), ["_end", "_row_id"]]
        .rename(columns={"_end": "event_date"})
    )
    event_dates = pd.DatetimeIndex(
        pd.concat([start_events["event_date"], end_events["event_date"]])
        .dropna()
        .drop_duplicates()
        .sort_values(),
        name=start_col,
    )

    starts_by_date = {
        date: group["_row_id"].to_numpy()
        for date, group in start_events.groupby("event_date", sort=False)
    }
    ends_by_date = {
        date: group["_row_id"].to_numpy()
        for date, group in end_events.groupby("event_date", sort=False)
    }

    row_by_id = intervals.set_index("_row_id")
    active_by_symbol: dict[str, set[int]] = {}
    current = pd.Series(index=symbols_idx, dtype="object")
    snapshots: list[pd.Series] = []

    order_cols = list(sort_cols or ())
    for col in (start_col, priority_col):
        if col and col not in order_cols and col in intervals.columns:
            order_cols.append(col)
    for col in ("_start", "_priority", "_row_id"):
        if col not in order_cols:
            order_cols.append(col)

    def choose_latest(row_ids: set[int]) -> Any:
        candidates = row_by_id.loc[list(row_ids)]
        candidates = candidates.sort_values(order_cols)
        return candidates.iloc[-1]["_value"]

    for event_date in event_dates:
        touched: set[str] = set()

        for row_id in ends_by_date.get(event_date, ()):
            row = row_by_id.loc[int(row_id)]
            symbol = str(row["_symbol"])
            active_set = active_by_symbol.get(symbol)
            if active_set:
                active_set.discard(int(row_id))
                touched.add(symbol)

        for row_id in starts_by_date.get(event_date, ()):
            row = row_by_id.loc[int(row_id)]
            symbol = str(row["_symbol"])
            active_by_symbol.setdefault(symbol, set()).add(int(row_id))
            touched.add(symbol)

        for symbol in touched:
            active_set = active_by_symbol.get(symbol) or set()
            current.loc[symbol] = choose_latest(active_set) if active_set else np.nan

        snapshot = current.copy()
        snapshot.name = event_date
        snapshots.append(snapshot)

    out = pd.DataFrame(snapshots)
    out.index = pd.DatetimeIndex(out.index, name=start_col)
    out.columns = symbols_idx
    return out.astype(dtype) if dtype is not None else out


def event_state_snapshots_to_otv(
    snapshots: pd.DataFrame,
    *,
    date_col: str,
    symbol_col: str,
    value_col: str,
    dropna: bool = True,
) -> pd.DataFrame:
    """Convert event-state snapshots to long OTV rows for raw_to_matrix."""

    stacked = snapshots.stack(future_stack=True).rename(value_col)
    if dropna:
        stacked = stacked.dropna()
    out = stacked.reset_index()
    out.columns = [date_col, symbol_col, value_col]
    return out


def event_state_asof_to_calendar(
    snapshots: pd.DataFrame,
    target_calendar: list[str] | pd.DatetimeIndex,
) -> pd.DataFrame:
    """Row-level merge-asof from event snapshots to a target calendar.

    This intentionally carries whole snapshot rows.  It does not fill within a
    row, so explicit NaN states remain NaN after the as-of expansion.
    """

    cal = _datetime_index_ns(target_calendar, name="date")
    if snapshots.empty:
        return pd.DataFrame(index=cal, columns=snapshots.columns)

    state = snapshots.copy()
    if not isinstance(state.index, pd.DatetimeIndex):
        state.index = _datetime_index_ns(state.index, name="date")
    else:
        state.index = _datetime_index_ns(state.index, name=state.index.name or "date")
    state = state.sort_index()
    state = state[~state.index.duplicated(keep="last")]

    events = pd.DataFrame(
        {
            "event_date": state.index,
            "_row_pos": np.arange(len(state), dtype="int64"),
        }
    )
    targets = pd.DataFrame({"date": cal})
    matched = pd.merge_asof(
        targets,
        events,
        left_on="date",
        right_on="event_date",
        direction="backward",
    )

    values = state.to_numpy(copy=False)
    dtype = values.dtype if values.dtype != object else object
    if values.dtype != object and not np.issubdtype(values.dtype, np.floating):
        dtype = "float64"
    out_values = np.full((len(cal), state.shape[1]), np.nan, dtype=dtype)
    valid = matched["_row_pos"].notna().to_numpy()
    if valid.any():
        row_pos = matched.loc[valid, "_row_pos"].astype("int64").to_numpy()
        out_values[np.flatnonzero(valid), :] = values[row_pos, :]

    out = pd.DataFrame(out_values, index=cal, columns=state.columns)
    out.index.name = "date"
    return out


def sparse_observation_asof_to_calendar(
    observations: pd.DataFrame,
    target_calendar: list[str] | pd.DatetimeIndex,
) -> pd.DataFrame:
    """Column-level backward as-of for sparse OTV observations.

    Here NaN means "no observation for this symbol on this event date".  Each
    column is independently matched to the latest non-null observation at or
    before each target date.
    """

    cal = _datetime_index_ns(target_calendar, name="date")
    if observations.empty:
        return pd.DataFrame(index=cal, columns=observations.columns)

    df = observations.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        try:
            df.index = _datetime_index_ns(df.index, name="date")
        except Exception:
            if len(df) == 1:
                values = np.repeat(df.to_numpy(copy=True), len(cal), axis=0)
                return pd.DataFrame(values, index=cal, columns=df.columns)
            raise
    else:
        df.index = _datetime_index_ns(df.index, name=df.index.name or "date")
    df = df.sort_index()

    values = df.to_numpy(copy=False)
    dtype = values.dtype if values.dtype != object else object
    if values.dtype != object and not np.issubdtype(values.dtype, np.floating):
        dtype = "float64"
    out_values = np.full((len(cal), df.shape[1]), np.nan, dtype=dtype)
    event_dates = pd.DatetimeIndex(df.index)

    for col_pos in range(df.shape[1]):
        col_values = values[:, col_pos]
        valid_obs = pd.notna(col_values)
        if not valid_obs.any():
            continue
        obs_dates = event_dates[valid_obs]
        obs_values = col_values[valid_obs]
        row_pos = obs_dates.searchsorted(cal, side="right") - 1
        valid_targets = row_pos >= 0
        if valid_targets.any():
            out_values[valid_targets, col_pos] = obs_values[row_pos[valid_targets]]

    out = pd.DataFrame(out_values, index=cal, columns=df.columns)
    out.index.name = "date"
    return out


def event_state_at(snapshots: pd.DataFrame, T: str | pd.Timestamp) -> pd.Series:
    """Return the latest complete event-state row with event_date <= T."""

    if snapshots.empty:
        return pd.Series(dtype=float, name=str(T)[:10])

    state = snapshots.copy()
    if not isinstance(state.index, pd.DatetimeIndex):
        state.index = _datetime_index_ns(state.index, name="date")
    else:
        state.index = _datetime_index_ns(state.index, name=state.index.name or "date")
    state = state.sort_index()
    state = state[~state.index.duplicated(keep="last")]
    pos = state.index.searchsorted(pd.Timestamp(T), side="right") - 1
    if pos < 0:
        return pd.Series(dtype=float, name=str(T)[:10])
    result = state.iloc[int(pos)].copy()
    result.name = str(T)[:10]
    return result
