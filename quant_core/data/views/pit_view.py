"""PointInTimeView — 财报防未来信息视图。

财务数据特殊性:
- report_date (报告期, 如 2024Q1 → 2024-03-31): 财报描述的会计期间
- announce_date (公告日, 如 2024-04-25): 数据真正"可获取"的日期

朴素错误: 用 report_date 当 index 直接构因子 → 引入未来信息 (用 Q1 数据时
其实 Q1 报告还没发出来)。

PIT 视图基于 announce_date 切片: 给 obs_date, 返回所有"在 obs_date 当天可见"的财报记录。
"""

from __future__ import annotations

import pandas as pd


class PointInTimeView:
    """PIT 视图 (基于 announce_date 切)。

    输入: long-form DataFrame, 含列 [asset_col, report_date_col, announce_date_col, *value_cols]
    """

    def __init__(
        self,
        df: pd.DataFrame,
        *,
        asset_col: str = "order_book_id",
        report_date_col: str = "report_date",
        announce_date_col: str = "announce_date",
    ) -> None:
        for col in (asset_col, report_date_col, announce_date_col):
            if col not in df.columns:
                raise ValueError(f"PIT view 输入缺列: {col}")
        self.df = df.copy()
        self.df[announce_date_col] = self.df[announce_date_col].astype(str)
        self.df[report_date_col] = self.df[report_date_col].astype(str)
        self.asset_col = asset_col
        self.report_date_col = report_date_col
        self.announce_date_col = announce_date_col

    def visible_at(self, obs_date: str) -> pd.DataFrame:
        """返回 obs_date 当天可见 (announce_date ≤ obs_date) 的所有记录。"""
        return self.df[self.df[self.announce_date_col] <= str(obs_date)].copy()

    def latest_visible(self, obs_date: str, value_col: str) -> pd.Series:
        """每只资产在 obs_date 时最新一期的 value_col 值 (按 report_date 取最大)。"""
        visible = self.visible_at(obs_date)
        if visible.empty:
            return pd.Series(dtype=float, name=value_col)
        # 每个 asset 取 announce_date ≤ obs_date 中 report_date 最大的一行
        idx = visible.groupby(self.asset_col)[self.report_date_col].idxmax()
        latest_rows = visible.loc[idx]
        return latest_rows.set_index(self.asset_col)[value_col].rename(value_col)

    def panel(self, obs_dates: list[str], value_col: str) -> pd.DataFrame:
        """构造 date × asset 的 PIT 面板 (每行是 obs_date 当天可见的 latest)。"""
        rows = {d: self.latest_visible(d, value_col) for d in obs_dates}
        return pd.DataFrame(rows).T

    def assert_no_future_leak(self) -> None:
        """sanity check: announce_date >= report_date (会计上不可能反过来)。"""
        bad = self.df[self.df[self.announce_date_col] < self.df[self.report_date_col]]
        if not bad.empty:
            raise ValueError(
                f"PIT 数据异常: announce_date < report_date 的记录 {len(bad)} 行 (前 5):\n"
                f"{bad.head(5).to_string()}"
            )
