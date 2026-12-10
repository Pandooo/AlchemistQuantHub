"""PIT (Point-in-Time) 矩阵契约、长宽成形、事件状态快照与重采样工具。

标准 PIT 矩阵形状::

    行索引: MultiIndex(ann_date, biz_date)   两层均为 datetime64
    列:     symbol (证券/标的标识)
    值:     标量

- ``ann_date`` 是**可见日**（公告日 / 交易日），用于 PIT 切片 ``ann_date <= T``；
- ``biz_date`` 是**业务日**（报告期 / 交易日），用于下游按业务期对齐。
- 行情类数据 ``ann_date == biz_date``；财报/预期修订类数据通常 ``ann_date >= biz_date``。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np
import pandas as pd

#: PIT 矩阵行索引层名（顺序固定）
PIT_INDEX: tuple[str, str] = ("ann_date", "biz_date")


class PITContractError(ValueError):
    """DataFrame 不满足 PIT 矩阵契约。"""


def is_pit_index(index: pd.Index) -> bool:
    """判断索引前两层是否为标准 ``MultiIndex(ann_date, biz_date)``。"""
    return (
        isinstance(index, pd.MultiIndex)
        and index.nlevels >= 2
        and tuple(index.names[:2]) == PIT_INDEX
    )


def validate_pit_frame(
    df: Any,
    matrix_name: str = "",
    *,
    allow_nat_ann: bool = False,
    check_ann_ge_biz: bool = True,
) -> None:
    """校验 DataFrame 是否满足 PIT 矩阵契约，不合法抛出 ``PITContractError``。"""
    who = f"{matrix_name}: " if matrix_name else ""

    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"{who}必须是 pandas.DataFrame, 收到 {type(df).__name__}")
    if df.empty:
        raise PITContractError(f"{who}frame 为空")

    idx = df.index
    if not isinstance(idx, pd.MultiIndex) or idx.nlevels != 2:
        raise PITContractError(
            f"{who}行索引必须是 2 层 MultiIndex{PIT_INDEX}, "
            f"收到 {type(idx).__name__}(nlevels={getattr(idx, 'nlevels', 1)})。"
            "长表请先用 to_pit() 成形，宽表请用 wide_to_pit() 成形。"
        )
    if tuple(idx.names) != PIT_INDEX:
        raise PITContractError(f"{who}索引层名必须是 {PIT_INDEX}, 收到 {tuple(idx.names)}")

    for lvl, name in enumerate(PIT_INDEX):
        values = idx.get_level_values(lvl)
        if not pd.api.types.is_datetime64_any_dtype(values):
            raise PITContractError(
                f"{who}{name} 必须是 datetime64, 收到 {values.dtype}。"
                "字符串日期请先 pd.to_datetime()"
            )

    ann = idx.get_level_values(0)
    biz = idx.get_level_values(1)
    if not allow_nat_ann and ann.isna().any():
        n = int(ann.isna().sum())
        raise PITContractError(
            f"{who}ann_date 含 {n} 个 NaT —— PIT 切片 (ann_date <= T) 对 NaT 恒为假, "
            "这些行永远取不到。确需保留请传 allow_nat_ann=True"
        )

    if idx.duplicated().any():
        n = int(idx.duplicated().sum())
        sample = idx[idx.duplicated()][:3].tolist()
        raise PITContractError(
            f"{who}(ann_date, biz_date) 有 {n} 处重复, 样例 {sample}。"
            "同一可见日的同一业务日只能有一行 —— 多口径请拆成多个 matrix 或先按业务规则去重"
        )

    if check_ann_ge_biz:
        both = ~(ann.isna() | biz.isna())
        bad = both & (ann < biz)
        if bad.any():
            n = int(bad.sum())
            i = int(bad.argmax())
            raise PITContractError(
                f"{who}有 {n} 行 ann_date < biz_date (样例 ann={ann[i]} < biz={biz[i]})。"
                "公告日早于报告期意味着未来信息。预告/预测类数据确需如此请传 check_ann_ge_biz=False"
            )

    cols = df.columns
    if cols.duplicated().any():
        dup = cols[cols.duplicated()].unique().tolist()[:5]
        raise PITContractError(f"{who}列 (symbol) 有重复: {dup}")
    if any(c in PIT_INDEX for c in cols):
        raise PITContractError(
            f"{who}列名不能占用索引层名 {PIT_INDEX} —— 说明 reset_index 后没重新 set_index"
        )


def to_pit(
    df: pd.DataFrame,
    *,
    symbol: str,
    value: str,
    ann_date: str,
    biz_date: str | None = None,
    agg: str = "last",
) -> pd.DataFrame:
    """长表 -> PIT 矩阵 (``MultiIndex(ann_date, biz_date) × symbol``)。

    ``biz_date`` 省略时取 ``ann_date``（行情/日频截面 ``ann == biz``）。
    同一 ``(ann, biz, symbol)`` 有多行时按 ``agg`` 归并（默认 ``'last'``）。
    """
    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"to_pit 需要 DataFrame, 收到 {type(df).__name__}")
    biz_date = biz_date or ann_date
    need = {symbol, value, ann_date, biz_date}
    missing = need - set(df.columns)
    if missing:
        raise PITContractError(
            f"to_pit: 列不存在 {sorted(missing)}; frame 有 {list(df.columns)[:12]}"
        )

    out = (
        df[[ann_date, biz_date, symbol, value]].copy()
        if biz_date != ann_date
        else df[[ann_date, symbol, value]].copy()
    )
    out["__ann"] = pd.to_datetime(out[ann_date], errors="coerce")
    out["__biz"] = (
        pd.to_datetime(out[biz_date], errors="coerce")
        if biz_date != ann_date
        else out["__ann"]
    )

    pivoted = out.pivot_table(
        index=["__ann", "__biz"],
        columns=symbol,
        values=value,
        aggfunc=agg,
    )
    pivoted.index.names = list(PIT_INDEX)
    pivoted.columns.name = None
    return pivoted.sort_index()


def wide_to_pit(
    df: pd.DataFrame,
    *,
    date_col: str | None = None,
    ann_date: str | pd.Timestamp | None = None,
) -> pd.DataFrame:
    """将普通日期宽表 (``date × symbol``) 升级为标准 ``MultiIndex(ann_date, biz_date)``。

    - 若已为 2 层 ``MultiIndex(ann_date, biz_date)``，仅规范两层为 datetime64 并排序；
    - 若传入 ``date_col``，先将该列设为索引；
    - ``ann_date`` 为 None 时设 ``ann_date == biz_date``；否则所有行共享指定公告日。
    """
    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"wide_to_pit 需要 DataFrame, 收到 {type(df).__name__}")
    out = df.copy()
    if date_col is not None:
        if date_col not in out.columns:
            raise PITContractError(f"wide_to_pit: date_col {date_col!r} 不存在于列中")
        out = out.set_index(date_col)

    if isinstance(out.index, pd.MultiIndex) and out.index.nlevels == 2:
        ann = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(0), errors="coerce"))
        biz = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(1), errors="coerce"))
        out.index = pd.MultiIndex.from_arrays([ann, biz], names=list(PIT_INDEX))
    else:
        biz = pd.DatetimeIndex(pd.to_datetime(out.index, errors="coerce"))
        if ann_date is not None:
            ann = pd.DatetimeIndex([pd.Timestamp(ann_date)] * len(biz))
        else:
            ann = biz
        out.index = pd.MultiIndex.from_arrays([ann, biz], names=list(PIT_INDEX))

    out.columns.name = None
    return out.sort_index()


def describe_pit(df: pd.DataFrame) -> dict[str, Any]:
    """轻量体检摘要（不抛异常）。"""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return {"ok": False, "why": "非 DataFrame 或空"}
    idx = df.index
    ok = isinstance(idx, pd.MultiIndex) and tuple(idx.names) == PIT_INDEX
    d: dict[str, Any] = {
        "ok": ok,
        "rows": len(df),
        "symbols": df.shape[1],
        "index_names": tuple(idx.names),
    }
    if ok:
        ann = idx.get_level_values(0)
        d["ann_range"] = (str(ann.min()), str(ann.max()))
    return d


# ---------------------------------------------------------------------------
# 事件区间状态快照 & 稀疏观测 as-of 展开
# ---------------------------------------------------------------------------


def _datetime_index_ns(values: Any, *, name: str | None = None) -> pd.DatetimeIndex:
    """统一 pandas/Arrow 时间戳精度为 datetime64[ns]。"""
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
    """将半开区间事件表 ``[start_col, end_col)`` 构建为事件日完整状态快照。

    在每个进入/退出事件日输出全横截面状态，NaN 明确表示该标的当日无有效状态。
    """
    required = {symbol_col, start_col, end_col, value_col}
    if priority_col is not None:
        required.add(priority_col)
    missing = required - set(raw_df.columns)
    if missing:
        raise ValueError(f"build_event_state_snapshots: missing columns {sorted(missing)}")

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
        intervals["_priority"] = pd.to_numeric(intervals[priority_col], errors="coerce").fillna(0)
    else:
        intervals["_priority"] = intervals[priority_col].map(priority_map).fillna(0)

    symbols_idx = (
        pd.Index([str(v) for v in symbols], name=symbol_col)
        if symbols is not None
        else pd.Index(sorted(intervals["_symbol"].unique()), name=symbol_col)
    )

    if intervals.empty:
        return pd.DataFrame(columns=symbols_idx, dtype=dtype)

    start_events = intervals[["_start", "_row_id"]].rename(columns={"_start": "event_date"})
    end_events = intervals.loc[intervals["_end"].notna(), ["_end", "_row_id"]].rename(
        columns={"_end": "event_date"}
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
    """将完整事件状态快照转为长表 ``[date_col, symbol_col, value_col]``。"""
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
    """按整行 backward merge-asof 将完整状态快照展开到目标日历（保留显式 NaN）。"""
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
        {"event_date": state.index, "_row_pos": np.arange(len(state), dtype="int64")}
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
    """逐列 backward as-of 将稀疏观测表展开到目标日历。"""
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
    """返回 ``event_date <= T`` 的最新完整状态快照行。"""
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


# ---------------------------------------------------------------------------
# 季度/年度 enddate 宽表 + 公告日偏移表 -> 日频 PIT 重采样
# ---------------------------------------------------------------------------


def _enddate_to_anndate(values_df: pd.DataFrame, pit_df: pd.DataFrame) -> pd.DataFrame:
    """将 (enddate × symbol) 数值表 + 公告日相对 1970-01-01 天数表 -> [symbol, anndate, value]。"""
    values_idx = pd.to_datetime(values_df.index)
    pit_idx = pd.to_datetime(pit_df.index)
    common = values_idx.intersection(pit_idx)
    vals = values_df.loc[[str(x) for x in values_df.index if pd.Timestamp(x) in common]]
    pits = pit_df.loc[[str(x) for x in pit_df.index if pd.Timestamp(x) in common]]

    val_long = vals.stack(future_stack=True).rename("value").reset_index()
    val_long.columns = ["enddate", "symbol", "value"]
    pit_long = pits.stack(future_stack=True).rename("days").reset_index()
    pit_long.columns = ["enddate", "symbol", "days"]

    merged = val_long.merge(pit_long, on=["enddate", "symbol"], how="inner")
    merged = merged.dropna(subset=["days"])
    if merged.empty:
        return pd.DataFrame(columns=["symbol", "anndate", "value"])

    epoch = pd.Timestamp("1970-01-01")
    merged["anndate"] = epoch + pd.to_timedelta(merged["days"].astype("int64"), unit="D")
    merged = merged.sort_values(["symbol", "anndate", "enddate"])
    merged = merged.drop_duplicates(subset=["symbol", "anndate"], keep="last")
    return merged[["symbol", "anndate", "value"]]


def asof_resample_to_daily(
    values_df: pd.DataFrame,
    pit_df: pd.DataFrame,
    target_dates: list[str] | pd.DatetimeIndex,
) -> pd.DataFrame:
    """将 enddate 索引表 + 公告日天数偏移表按 backward merge_asof 重采样到目标日历。"""
    target_ts = (
        target_dates if isinstance(target_dates, pd.DatetimeIndex) else pd.to_datetime(list(target_dates))
    )

    long = _enddate_to_anndate(values_df, pit_df)
    if long.empty:
        return pd.DataFrame(
            index=[str(d) for d in target_ts],
            columns=values_df.columns,
            dtype=float,
        )

    symbols = sorted(long["symbol"].unique())
    out = pd.DataFrame(index=target_ts, columns=symbols, dtype=float)

    target_frame = pd.DataFrame({"date": target_ts}).sort_values("date")
    for symbol in symbols:
        rows = long[long["symbol"] == symbol][["anndate", "value"]].sort_values("anndate")
        if rows.empty:
            continue
        rows = rows.rename(columns={"anndate": "date"})
        merged = pd.merge_asof(target_frame, rows, on="date", direction="backward")
        out[symbol] = merged["value"].values

    out = out.reindex(columns=values_df.columns)
    out.index = pd.Index([str(d) for d in target_ts], name="date")
    out.columns.name = "symbol"
    return out
