"""OTTVView — 日内高频时点 matrix 查询 helper。

matrix index=单 DatetimeIndex (分钟级 timestamp), columns=symbol
- events_on(date) → DataFrame (date 当日所有 (datetime × symbol) 切片)
- intraday_at(date, time) → Series (具体时刻的横截面)
- daily_count(symbol) → Series (按日 count 有数据的分钟数)

★ 历史修订 (2026-05-12): 输入 matrix 已从 MultiIndex(date, datetime) 改为单 DatetimeIndex.
"""

from __future__ import annotations

import pandas as pd


class OTTVView:
    def __init__(self, df: pd.DataFrame) -> None:
        if not isinstance(df.index, pd.DatetimeIndex):
            raise ValueError(
                f"OTTVView 输入必须是 DatetimeIndex, 收到 {type(df.index).__name__}"
            )
        self.df = df

    def events_on(self, date: str) -> pd.DataFrame:
        """取某日所有分钟数据 (利用 pandas partial datetime indexing)。"""
        try:
            sub = self.df.loc[str(date)]
        except KeyError:
            return self.df.iloc[0:0]
        # df.loc[date] 单日返回 DataFrame, 多 row 仍为 DataFrame
        if isinstance(sub, pd.Series):
            return sub.to_frame().T
        return sub

    def intraday_at(self, date: str, time: str) -> pd.Series:
        """取具体时刻横截面 (datetime = date + time)。"""
        try:
            ts = pd.Timestamp(f"{date} {time}")
            row = self.df.loc[ts]
            return row.dropna() if isinstance(row, pd.Series) else row.iloc[0]
        except KeyError:
            return pd.Series(dtype=object)

    def daily_count(self, symbol: str | None = None) -> pd.Series:
        """按日统计有数据的分钟数 (symbol=None 时按行统计 any-not-null)。"""
        if symbol is not None:
            if symbol not in self.df.columns:
                return pd.Series(dtype=int)
            sub = self.df[symbol].dropna()
            counts = sub.groupby(sub.index.date).count()
        else:
            counts = self.df.notna().any(axis=1).groupby(self.df.index.date).sum()
        counts.index = pd.Index([str(d) for d in counts.index], name="date")
        return counts.astype(int)

    def dates(self) -> list[str]:
        """返回所有交易日 (从 datetime index 提取)。"""
        return sorted({str(d) for d in pd.DatetimeIndex(self.df.index).date})
