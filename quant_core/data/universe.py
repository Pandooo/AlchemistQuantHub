"""Universe — 股票池抽象。

支持 CSI 全指 / HS300 / CSI500 / CSI1000 / custom + ST/停牌过滤。

按日成分股 (members_for_date / members_for_dates):
- custom: 静态成员
- 标准指数池: 优先走单 universe 一个 OTV membership matrix
  - gild_cn_eq_stock_universe_1d_{pool}_member: date × symbol 0/1
  - matrix 缺失时再兜底 gild_cn_eq_index_members interval view
    (indate <= T < outdate, outdate=NULL 表示当前仍在指数)
  - 旧 OOTV member_weight matrix 仅作为兼容旧产物的 fallback
- all_market: 不预先缩窄 ids; execute_factor 运行时优先用 all_market
  membership matrix, 缺失时用 listed_date 构造全 A 历史上市 mask 并逐 bar 裁剪
  symbol columns
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from datetime import date
from typing import Iterable

import pandas as pd

from quant_core.data.adapter.code_style import default_code_style, translate
from quant_core.data.adapter.symbol_normalize import normalize_symbol


class UniverseMembershipNotAvailable(LookupError):
    """指定池的成员 view / matrix 缺失。"""


INDEX_CODE_BY_POOL = {
    "csi_all": "000985",
    "csi_total": "000985",
    "zzqz": "000985",
    "hs300": "000300",
    "csi300": "000300",
    "csi500": "000905",
    "csi1000": "000852",
}

INDEX_MEMBERSHIP_MATRIX_BY_POOL = {
    "csi_all": "gild_cn_eq_stock_universe_1d_csi_all_member",
    "csi_total": "gild_cn_eq_stock_universe_1d_csi_all_member",
    "zzqz": "gild_cn_eq_stock_universe_1d_csi_all_member",
    "hs300": "gild_cn_eq_stock_universe_1d_hs300_member",
    "csi300": "gild_cn_eq_stock_universe_1d_hs300_member",
    "csi500": "gild_cn_eq_stock_universe_1d_csi500_member",
    "csi1000": "gild_cn_eq_stock_universe_1d_csi1000_member",
}


@dataclass
class Universe:
    pool: str
    members: list[str] = field(default_factory=list)  # 静态成员 (custom 模式)
    st_filter: bool = True
    listed_days_gt: int = 60
    suspended_filter: bool = True
    index_code: str | None = None
    member_dataset: str = "gild_cn_eq_index_members"

    @classmethod
    def csi_all(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi_all",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000985",
        )

    @classmethod
    def hs300(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="hs300",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000300",
        )

    @classmethod
    def csi500(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi500",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000905",
        )

    @classmethod
    def csi1000(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi1000",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000852",
        )

    @classmethod
    def all_market(cls) -> "Universe":
        """全市场 — ids=None 全量加载, 执行期用 all_market matrix / listed_date 做逐 bar symbol PIT。"""
        return cls(pool="all_market", st_filter=False, suspended_filter=False)

    @classmethod
    def custom(cls, codes: list[str]) -> "Universe":
        return cls(pool="custom", members=list(codes), st_filter=False, suspended_filter=False)

    @classmethod
    def index_members(
        cls,
        index_code: str,
        *,
        pool: str | None = None,
        st_filter: bool = True,
        suspended_filter: bool = True,
    ) -> "Universe":
        code = str(index_code).split(".")[0].zfill(6)
        return cls(
            pool=pool or f"index:{code}",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code=code,
        )

    def matrix_name_for_membership(self) -> str:
        """对应的单 universe membership matrix 命名。"""
        if self.pool == "all_market":
            return "ricequant_cn_eq_stock_universe_1d_all_market_member"
        if self.pool in INDEX_MEMBERSHIP_MATRIX_BY_POOL:
            return INDEX_MEMBERSHIP_MATRIX_BY_POOL[self.pool]
        code = self._index_code()
        if code:
            return f"gild_cn_eq_stock_universe_1d_index_{code}_member"
        return f"gild_cn_eq_stock_universe_1d_{self.pool}_member"

    def members_for_date(
        self,
        target: str | date | pd.Timestamp,
        *,
        strict: bool = False,
    ) -> list[str]:
        """返回 target 日的 universe 成员列表。

        - custom: 静态 members
        - all_market: 空列表 (上层 ids=None 表示全量加载; execute_factor 另做 symbol PIT)
        - 标准池: 优先走 per-universe membership matrix; matrix 不可用时兼容 interval view;
          都缺失时 strict 抛错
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

        matrix_error: Exception | None = None
        try:
            df = self._load_membership_matrix()
        except FileNotFoundError as exc:
            matrix_error = exc
        else:
            df.index = pd.Index([str(value)[:10] for value in df.index], name="date")
            if isinstance(df.columns, pd.MultiIndex):
                return self._extract_ootv(df, normalized)
            return self._extract_bool_matrix(df, normalized)

        view_error: Exception | None = None
        if self._index_code():
            try:
                return self._members_from_index_view(normalized)
            except (FileNotFoundError, KeyError, ValueError) as exc:
                view_error = exc

        try:
            df = self._load_legacy_membership_matrix()
        except FileNotFoundError as exc:
            details = f"matrix={matrix_error}; view={view_error}; legacy={exc}"
            msg = f"[Universe] {self.pool} 成员 view/matrix 缺失: {details}"
            if strict:
                raise UniverseMembershipNotAvailable(msg) from exc
            warnings.warn(msg + " — 降级返回静态 members (可能为空)", stacklevel=2)
            return {d: list(self.members) for d in normalized}

        df.index = pd.Index([str(value)[:10] for value in df.index], name="date")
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
        return adapter.load_panel(self.matrix_name_for_membership())

    def _load_legacy_membership_matrix(self) -> pd.DataFrame:
        from quant_core.data.adapter.matrix_query import MatrixAdapter

        adapter = MatrixAdapter()
        return adapter.get_matrix(
            f"gild_cn_eq_index_static_member_weight_{self.pool}",
            warn_stale=False,
        )

    def _index_code(self) -> str | None:
        if self.index_code:
            return str(self.index_code).split(".")[0].zfill(6)
        return INDEX_CODE_BY_POOL.get(self.pool)

    def _members_from_index_view(self, targets: list[str]) -> dict[str, list[str]]:
        from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog

        index_code = self._index_code()
        if not index_code:
            raise ValueError(f"universe {self.pool!r} 没有 index_code")
        if not targets:
            return {}

        catalog = RawCatalog()
        spec = catalog.get(self.member_dataset)
        loader = ParquetPartitionLoader()
        end = pd.Timestamp(max(targets)).strftime("%Y-%m-%d 23:59:59")
        raw = loader.load_range(spec, end=end)
        return self._extract_interval_members(raw, targets, index_code)

    @staticmethod
    def _extract_interval_members(
        raw: pd.DataFrame,
        targets: list[str],
        index_code: str,
    ) -> dict[str, list[str]]:
        required = {"indexcode", "stockcode", "indate", "outdate"}
        missing = required - set(raw.columns)
        if missing:
            raise ValueError(f"index members raw 缺字段: {sorted(missing)}")

        frame = raw.loc[:, ["indexcode", "stockcode", "indate", "outdate"]].copy()
        frame["indexcode"] = frame["indexcode"].astype(str).str.split(".").str[0].str.zfill(6)
        frame = frame[frame["indexcode"] == str(index_code).split(".")[0].zfill(6)]
        if frame.empty:
            return {d: [] for d in targets}

        frame["indate"] = pd.to_datetime(frame["indate"], errors="coerce")
        frame["outdate"] = pd.to_datetime(frame["outdate"], errors="coerce")
        frame = frame.dropna(subset=["indate", "stockcode"])
        code_style = default_code_style()
        result: dict[str, list[str]] = {}
        for target in targets:
            t = pd.Timestamp(target)
            active = frame[(frame["indate"] <= t) & (frame["outdate"].isna() | (frame["outdate"] > t))]
            wind_codes = sorted({normalize_symbol(str(code), "stock") for code in active["stockcode"]})
            result[target] = [translate(code, code_style) for code in wind_codes]
        return result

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
