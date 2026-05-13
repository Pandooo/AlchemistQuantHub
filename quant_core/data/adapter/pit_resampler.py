"""quant_core.data.adapter.pit_resampler — 季度/年度 matrix → 日频 PIT 重采样

目的: BaseFactor 范式要求 dependencies 全部日频对齐, 季度/年度 financial matrix
(以 enddate 为 index) 不可直接消费. 此模块提供 PIT 安全的"按公告日 backward
merge_asof" 重采样, 把 enddate × symbol 表变成 date × symbol 日频面板.

实现要点: per-symbol 按 anndate 排序后, 用 pd.merge_asof(direction="backward") 把每个
target_date 映射到 anndate ≤ t 的最近一期 value, 全 PIT 安全.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd


def _enddate_to_anndate(values_df: pd.DataFrame, pit_df: pd.DataFrame) -> pd.DataFrame:
    """把 (enddate × symbol) 数值表 + (enddate × symbol) 公告天数表 → (anndate × symbol).

    pit_df 每格是 `(infopubldate - 1970-01-01).days`, 即公告日相对 epoch 偏移天数.
    返回长表 [symbol, anndate, value].
    """
    # values_df / pit_df index 都是 string 形式的 enddate
    values_idx = pd.to_datetime(values_df.index)
    pit_idx = pd.to_datetime(pit_df.index)
    common = values_idx.intersection(pit_idx)
    vals = values_df.loc[[str(x) for x in values_df.index if pd.Timestamp(x) in common]]
    pits = pit_df.loc[[str(x) for x in pit_df.index if pd.Timestamp(x) in common]]

    # 长表化: 每 (enddate, symbol) → (value, infopubldate_days)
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
    # 同 anndate × symbol 可能多条 (多季度同日公告), 取 enddate 最新者
    merged = merged.sort_values(["symbol", "anndate", "enddate"])
    merged = merged.drop_duplicates(subset=["symbol", "anndate"], keep="last")
    return merged[["symbol", "anndate", "value"]]


def asof_resample_to_daily(
    values_df: pd.DataFrame,
    pit_df: pd.DataFrame,
    target_dates: list[str] | pd.DatetimeIndex,
) -> pd.DataFrame:
    """把 enddate-索引的财务 matrix + 配套 infopubldate_days matrix → 目标交易日日频面板.

    Args:
        values_df: shape=(N_enddate, N_symbols), index=enddate (string), 财务值
        pit_df: shape=(N_enddate, N_symbols), 配套公告天数 matrix
                (字段如 `infopubldate_days_q` / `infopubldate_days_annual`)
        target_dates: 目标交易日历 (list[str] 或 DatetimeIndex), 通常来自 close matrix

    Returns:
        DataFrame shape=(N_target_dates, N_symbols), index=target_dates (string)
        每 (date, symbol) 取截止 date 公告的最近一期 value (backward merge_asof).
        无可用历史值的 → NaN.

    PIT 保证: target_date t 上的值仅来自 anndate ≤ t 的样本, 不引入 t+1 之后信息.
    """
    if isinstance(target_dates, pd.DatetimeIndex):
        target_ts = target_dates
    else:
        target_ts = pd.to_datetime(list(target_dates))

    long = _enddate_to_anndate(values_df, pit_df)
    if long.empty:
        return pd.DataFrame(
            index=[str(d) for d in target_ts],
            columns=values_df.columns,
            dtype=float,
        )

    symbols = sorted(long["symbol"].unique())
    out = pd.DataFrame(
        index=target_ts,
        columns=symbols,
        dtype=float,
    )

    target_frame = pd.DataFrame({"date": target_ts}).sort_values("date")
    for symbol in symbols:
        rows = long[long["symbol"] == symbol][["anndate", "value"]].sort_values("anndate")
        if rows.empty:
            continue
        rows = rows.rename(columns={"anndate": "date"})
        merged = pd.merge_asof(target_frame, rows, on="date", direction="backward")
        out[symbol] = merged["value"].values

    # 对齐到原 values_df.columns (补齐缺失列为 NaN)
    out = out.reindex(columns=values_df.columns)
    out.index = pd.Index([str(d) for d in target_ts], name="date")
    out.columns.name = "symbol"
    return out
