"""OOTVView — 多非日期主键 matrix 查询 helper。

例: 指数成分权重 (matrix index=date, columns=MultiIndex(index_code, member_code))
- members_at(date, index_code) → Series(member → weight)
- list_level0_values() → list[index_code]
- as_long_form(level0_value) → date × member 长格式
"""

from __future__ import annotations

import pandas as pd


class OOTVView:
    def __init__(self, df: pd.DataFrame) -> None:
        if not isinstance(df.columns, pd.MultiIndex) or df.columns.nlevels != 2:
            raise ValueError("OOTVView 输入必须是 MultiIndex columns (双 level)")
        self.df = df

    def list_level0_values(self) -> list[str]:
        return sorted({str(v) for v in self.df.columns.get_level_values(0)})

    def members_at(self, date: str, level0_value: str) -> pd.Series:
        """返回 t 时刻 level0_value 的所有 level1 → value (member → weight)。"""
        if date not in self.df.index:
            # 找最近 ≤ date 的快照 (OOTV 是稀疏 panel)
            candidate = self.df.index[self.df.index <= date]
            if len(candidate) == 0:
                return pd.Series(dtype=float)
            date = candidate[-1]
        cols = [c for c in self.df.columns if str(c[0]) == str(level0_value)]
        if not cols:
            return pd.Series(dtype=float)
        sub = self.df.loc[date, cols]
        return pd.Series({str(c[1]): float(v) for c, v in sub.items() if pd.notna(v)})

    def as_long_form(self, level0_value: str) -> pd.DataFrame:
        cols = [c for c in self.df.columns if str(c[0]) == str(level0_value)]
        sub = self.df.loc[:, cols].copy()
        sub.columns = [c[1] for c in sub.columns]
        return sub
