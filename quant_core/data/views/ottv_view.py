"""OTTVView — 一日多记录 matrix 查询 helper。

例: 异动 (matrix index=MultiIndex(date, datetime), columns=symbol)
- events_on(date) → DataFrame (date 当日所有 (datetime × symbol) 切片)
- daily_count(symbol) → Series (按日 count)
- intraday_at(date, time) → Series (具体时刻的横截面)
"""

from __future__ import annotations

import pandas as pd


class OTTVView:
    def __init__(self, df: pd.DataFrame) -> None:
        if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
            raise ValueError("OTTVView 输入必须是 MultiIndex index (双 level: date, datetime)")
        self.df = df

    def events_on(self, date: str) -> pd.DataFrame:
        try:
            return self.df.xs(str(date), level=0)
        except KeyError:
            return self.df.iloc[0:0]

    def intraday_at(self, date: str, time: str) -> pd.Series:
        try:
            row = self.df.loc[(str(date), str(time))]
            return row.dropna() if isinstance(row, pd.Series) else row.iloc[0]
        except KeyError:
            return pd.Series(dtype=object)

    def daily_count(self, symbol: str | None = None) -> pd.Series:
        """按日统计事件数 (symbol=None 时统计所有列总数)。"""
        if symbol is not None:
            if symbol not in self.df.columns:
                return pd.Series(dtype=int)
            sub = self.df[symbol].dropna()
            counts = sub.groupby(level=0).count()
        else:
            counts = self.df.notna().any(axis=1).groupby(level=0).sum()
        return counts.astype(int)

    def dates(self) -> list[str]:
        return sorted({str(d) for d in self.df.index.get_level_values(0)})
