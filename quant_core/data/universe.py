"""Universe — 股票池抽象。

支持 HS300 / CSI500 / CSI1000 / custom + ST/停牌过滤 (M1: 接口完整, 实际数据接入 M2)。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd


@dataclass
class Universe:
    pool: str
    members: list[str] = field(default_factory=list)  # 静态成员 (custom 模式)
    st_filter: bool = True
    listed_days_gt: int = 60
    suspended_filter: bool = True

    @classmethod
    def hs300(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(pool="hs300", st_filter=st_filter, suspended_filter=suspended_filter)

    @classmethod
    def csi500(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(pool="csi500", st_filter=st_filter, suspended_filter=suspended_filter)

    @classmethod
    def csi1000(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(pool="csi1000", st_filter=st_filter, suspended_filter=suspended_filter)

    @classmethod
    def custom(cls, codes: list[str]) -> "Universe":
        return cls(pool="custom", members=list(codes), st_filter=False, suspended_filter=False)

    def matrix_name_for_membership(self) -> str:
        """对应 matrix 命名 (HS300/CSI500/CSI1000), custom 走静态 members。"""
        return f"gild_cn_eq_index_static_member_weight_{self.pool}"

    def members_for_date(self, target: str | date | pd.Timestamp) -> list[str]:
        """返回 target 日的 universe 成员列表 (M1 简化: custom 直接返回; 标准池走 MatrixAdapter)。"""
        if self.pool == "custom":
            return list(self.members)
        # 标准池: 试图从 matrix 拿成员
        try:
            from quant_core.data.adapter.matrix_query import MatrixAdapter

            adapter = MatrixAdapter()
            df = adapter.get_matrix(self.matrix_name_for_membership(), warn_stale=False)
            if isinstance(df.columns, pd.MultiIndex):
                # OOTV: columns=[(index, member)]; level1 是成员
                return sorted(df.columns.get_level_values(1).unique().tolist())
            return sorted(df.columns.tolist())
        except (FileNotFoundError, ImportError):
            # M1 demo: 当 matrix 不在时返回空 + 警告
            return []

    def filter(self, df: pd.DataFrame, target: str | date | pd.Timestamp) -> pd.DataFrame:
        """按 universe 过滤 df 的列 (M2 增加 ST/suspended filter)。"""
        members = self.members_for_date(target)
        if not members:
            return df
        return df.reindex(columns=members)
