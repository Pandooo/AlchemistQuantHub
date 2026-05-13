"""Universe — 股票池抽象。

支持 HS300 / CSI500 / CSI1000 / custom + ST/停牌过滤。

按日成分股 (members_for_date / members_for_dates):
- custom: 静态成员
- 标准池: 走 MatrixAdapter, 优先按日成分矩阵; matrix 不存在时回退静态 + 警告
  - bool / 0-1 矩阵 (date × symbol): 按日切 True 的 symbols
  - OOTV (columns=MultiIndex[index, symbol]): level1 是成员, 各日合并
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

import pandas as pd


class UniverseMembershipNotAvailable(LookupError):
    """指定池的成员 matrix 缺失。"""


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
    def all_market(cls) -> "Universe":
        """全市场 — 不做 universe 过滤; FactorRunner 应解释为 ids=None。"""
        return cls(pool="all_market", st_filter=False, suspended_filter=False)

    @classmethod
    def custom(cls, codes: list[str]) -> "Universe":
        return cls(pool="custom", members=list(codes), st_filter=False, suspended_filter=False)

    def matrix_name_for_membership(self) -> str:
        """对应 matrix 命名 (HS300/CSI500/CSI1000); custom/all_market 不走 matrix。"""
        return f"gild_cn_eq_index_static_member_weight_{self.pool}"

    def members_for_date(
        self,
        target: str | date | pd.Timestamp,
        *,
        strict: bool = False,
    ) -> list[str]:
        """返回 target 日的 universe 成员列表。

        - custom: 静态 members
        - all_market: 空列表 (上层 ids=None 表示全市场)
        - 标准池: 走 matrix, 缺失时 strict 抛错, 否则警告 + 返回静态 fallback
        """
        return self.members_for_dates([target], strict=strict).get(self._normalize_date(target), [])

    def members_for_dates(
        self,
        targets: Iterable[str | date | pd.Timestamp],
        *,
        strict: bool = False,
    ) -> dict[str, list[str]]:
        """批量按日成员; 主入口给 FactorRunner 用。"""
        normalized = [self._normalize_date(t) for t in targets]
        if self.pool == "custom":
            return {d: list(self.members) for d in normalized}
        if self.pool == "all_market":
            return {d: [] for d in normalized}

        try:
            df = self._load_membership_matrix()
        except FileNotFoundError as exc:
            msg = f"[Universe] {self.pool} 成员 matrix 缺失: {exc}"
            if strict:
                raise UniverseMembershipNotAvailable(msg) from exc
            warnings.warn(msg + " — 降级返回静态 members (可能为空)", stacklevel=2)
            return {d: list(self.members) for d in normalized}

        df.index = pd.Index([str(value) for value in df.index], name="date")
        if isinstance(df.columns, pd.MultiIndex):
            return self._extract_ootv(df, normalized)
        return self._extract_bool_matrix(df, normalized)

    def filter(self, df: pd.DataFrame, target: str | date | pd.Timestamp) -> pd.DataFrame:
        """按 universe 过滤 df 的列 (M2 增加 ST/suspended filter)。"""
        members = self.members_for_date(target)
        if not members:
            return df
        return df.reindex(columns=members)

    # ----- 内部 -----

    def _load_membership_matrix(self) -> pd.DataFrame:
        from quant_core.data.adapter.matrix_query import MatrixAdapter

        adapter = MatrixAdapter()
        return adapter.get_matrix(self.matrix_name_for_membership(), warn_stale=False)

    @staticmethod
    def _normalize_date(value: str | date | pd.Timestamp) -> str:
        if hasattr(value, "strftime"):
            return value.strftime("%Y-%m-%d")
        return str(value)

    def _extract_ootv(
        self,
        df: pd.DataFrame,
        targets: list[str],
    ) -> dict[str, list[str]]:
        """OOTV: columns=MultiIndex[index, symbol], values=weight (NaN = 非成员)。"""
        result: dict[str, list[str]] = {}
        for target in targets:
            if target not in df.index:
                result[target] = []
                continue
            row = df.loc[target]
            valid = row.dropna()
            symbols = sorted({sym for _, sym in valid.index})
            result[target] = symbols
        return result

    def _extract_bool_matrix(
        self,
        df: pd.DataFrame,
        targets: list[str],
    ) -> dict[str, list[str]]:
        """date × symbol bool/0-1 矩阵: 按日取 True 列。"""
        result: dict[str, list[str]] = {}
        for target in targets:
            if target not in df.index:
                result[target] = []
                continue
            row = df.loc[target].fillna(False)
            mask = row.astype(bool) if row.dtype != bool else row
            result[target] = sorted(str(col) for col, flag in mask.items() if flag)
        return result
