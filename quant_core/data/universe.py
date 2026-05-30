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
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import pandas as pd

from quant_core.data.adapter.code_style import default_code_style, translate
from quant_core.data.adapter.symbol_normalize import normalize_symbol


class UniverseMembershipNotAvailable(LookupError):
    """指定池的成员 view / matrix 缺失。"""


RICEQUANT_ALL_MARKET_MATRIX = "ricequant_cn_eq_stock_universe_1d_all_market_member"
RICEQUANT_INDEX_COMPONENT_DATASET = "rq_cn_indx_component"
RICEQUANT_INDEX_INSTRUMENT_DATASET = "rq_cn_indx_instrument"
GILD_INDEX_MEMBERS_DATASET = "gild_cn_eq_index_members"

LEGACY_INDEX_ALIASES = {
    "csi_all": "000985.XSHG",
    "csi_total": "000985.XSHG",
    "zzqz": "000985.XSHG",
    "csi985": "000985.XSHG",
    "csi_985": "000985.XSHG",
    "csi2000": "932000.INDX",
    "zz2000": "932000.INDX",
    "csi800": "000906.XSHG",
    "zz800": "000906.XSHG",
    "hs300": "000300.XSHG",
    "csi300": "000300.XSHG",
    "sse50": "000016.XSHG",
    "sz50": "000016.XSHG",
    "csi500": "000905.XSHG",
    "csi1000": "000852.XSHG",
    "a500": "000510.XSHG",
    "csi_a500": "000510.XSHG",
}

INDEX_CODE_BY_POOL = {
    alias: code.split(".")[0]
    for alias, code in LEGACY_INDEX_ALIASES.items()
}


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _strip_index_prefix(value: str) -> str:
    text = str(value or "").strip()
    lowered = text.lower()
    for prefix in ("index:", "rq_index:", "ricequant_index:", "gild_index:"):
        if lowered.startswith(prefix):
            return text.split(":", 1)[1].strip()
    return text


def _normalize_rq_suffix(code: str, suffix: str) -> str:
    suffix_u = suffix.upper()
    suffix_map = {
        "SH": "XSHG",
        "SS": "XSHG",
        "XSHG": "XSHG",
        "SZ": "XSHE",
        "XSHE": "XSHE",
        "BJ": "BJSE",
        "BSE": "BJSE",
        "BJSE": "BJSE",
        "XBEI": "XBEI",
    }
    return f"{str(code).zfill(6)}.{suffix_map.get(suffix_u, suffix_u)}"


@lru_cache(maxsize=1)
def _index_instrument_frame() -> pd.DataFrame:
    from quant_core.data.raw_layer import ParquetPartitionLoader, RawCatalog

    root = _project_root()
    catalog = RawCatalog(
        registry_path=root / "data/registry.yaml",
        raw_root=root / ".data/raw",
    )
    spec = catalog.get(RICEQUANT_INDEX_INSTRUMENT_DATASET)
    loader = ParquetPartitionLoader(root / ".data/raw")
    return loader.load_range(spec)


def _lookup_index_order_book_id(value: str, instrument_frame: pd.DataFrame | None = None) -> str | None:
    try:
        frame = instrument_frame if instrument_frame is not None else _index_instrument_frame()
    except Exception:  # noqa: BLE001 - 缺本地 raw 时由调用方决定是否 fallback/strict
        return None
    if frame.empty or "order_book_id" not in frame.columns:
        return None
    text = str(value).strip()
    code = text.split(".")[0].zfill(6) if text.split(".")[0].isdigit() else text
    candidates = frame[frame["order_book_id"].astype(str).str.split(".").str[0].str.zfill(6) == code]
    if candidates.empty and "symbol" in frame.columns:
        candidates = frame[frame["symbol"].astype(str).str.strip() == text]
    if candidates.empty and "abbrev_symbol" in frame.columns:
        candidates = frame[frame["abbrev_symbol"].astype(str).str.lower() == text.lower()]
    if candidates.empty:
        return None
    if "status" in candidates.columns:
        active = candidates[candidates["status"].astype(str).str.lower() == "active"]
        if not active.empty:
            candidates = active
    if "exchange" in candidates.columns:
        exchange = candidates[candidates["exchange"].astype(str).isin(["XSHG", "XSHE", "BJSE", "XBEI"])]
        if not exchange.empty:
            candidates = exchange
    return str(candidates.sort_values("order_book_id").iloc[0]["order_book_id"]).upper()


def _default_index_order_book_id(code: str) -> str:
    base = str(code).split(".")[0].zfill(6)
    if base.startswith("399"):
        return f"{base}.XSHE"
    return f"{base}.XSHG"


def normalize_index_order_book_id(
    value: str,
    *,
    strict: bool = False,
    instrument_frame: pd.DataFrame | None = None,
) -> str:
    """把任意指数 universe key 归一化成米筐 ``order_book_id``.

    新的全局 universe 标记使用 RiceQuant index code, 例如 ``000300.XSHG``。
    旧别名如 ``hs300`` / ``csi500`` 仅作为兼容入口, 立即归一化。
    """

    text = _strip_index_prefix(value)
    key = text.strip().lower().replace("-", "_")
    if key in LEGACY_INDEX_ALIASES:
        return LEGACY_INDEX_ALIASES[key]
    if "." in text:
        code, suffix = text.rsplit(".", 1)
        return _normalize_rq_suffix(code, suffix)
    if text.isdigit():
        found = _lookup_index_order_book_id(text, instrument_frame=instrument_frame)
        if found:
            return found
        if strict:
            raise UniverseMembershipNotAvailable(f"RiceQuant index instrument 中找不到指数代码: {text}")
        return _default_index_order_book_id(text)
    found = _lookup_index_order_book_id(text, instrument_frame=instrument_frame)
    if found:
        return found
    if strict:
        raise UniverseMembershipNotAvailable(f"RiceQuant index instrument 中找不到指数: {value!r}")
    return text.upper()


def index_membership_matrix_name(index_code: str) -> str:
    return gild_index_membership_matrix_name(index_code)


def ricequant_index_membership_matrix_name(index_code: str) -> str:
    order_book_id = normalize_index_order_book_id(index_code)
    code, exchange = order_book_id.split(".", 1)
    return f"ricequant_cn_eq_stock_universe_1d_index_{code.lower()}_{exchange.lower()}_member"


GILD_MEMBERSHIP_SLUG_BY_INDEX = {
    "000985.XSHG": "csi_all",
    "932000.INDX": "csi2000",
    "000852.XSHG": "csi1000",
    "000906.XSHG": "csi800",
    "000905.XSHG": "csi500",
    "000300.XSHG": "hs300",
    "000016.XSHG": "sse50",
    "000510.XSHG": "csi_a500",
}


def gild_index_membership_matrix_name(index_code: str) -> str:
    order_book_id = normalize_index_order_book_id(index_code)
    slug = GILD_MEMBERSHIP_SLUG_BY_INDEX.get(order_book_id)
    if slug is None:
        code = order_book_id.split(".", 1)[0].lower()
        slug = f"index_{code}"
    return f"gild_cn_eq_stock_universe_1d_{slug}_member"


INDEX_MEMBERSHIP_MATRIX_BY_POOL = {
    alias: index_membership_matrix_name(code)
    for alias, code in LEGACY_INDEX_ALIASES.items()
}


@dataclass
class Universe:
    pool: str
    members: list[str] = field(default_factory=list)  # 静态成员 (custom 模式)
    st_filter: bool = True
    listed_days_gt: int = 60
    suspended_filter: bool = True
    index_code: str | None = None
    member_dataset: str = GILD_INDEX_MEMBERS_DATASET

    @classmethod
    def csi_all(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi_all",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000985.XSHG",
        )

    @classmethod
    def hs300(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="hs300",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000300.XSHG",
        )

    @classmethod
    def csi500(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi500",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000905.XSHG",
        )

    @classmethod
    def csi1000(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi1000",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000852.XSHG",
        )

    @classmethod
    def csi2000(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi2000",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="932000.INDX",
        )

    @classmethod
    def csi800(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="csi800",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000906.XSHG",
        )

    @classmethod
    def sse50(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="sse50",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000016.XSHG",
        )

    @classmethod
    def csi_a500(cls, *, st_filter: bool = True, suspended_filter: bool = True) -> "Universe":
        return cls(
            pool="a500",
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code="000510.XSHG",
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
        code = normalize_index_order_book_id(index_code, strict=True)
        return cls(
            pool=pool or code,
            st_filter=st_filter,
            suspended_filter=suspended_filter,
            index_code=code,
        )

    def matrix_name_for_membership(self) -> str:
        """对应的单 universe membership matrix 命名。"""
        if self.pool == "all_market":
            return RICEQUANT_ALL_MARKET_MATRIX
        code = self._index_code()
        if code:
            return index_membership_matrix_name(code)
        if self.pool in INDEX_MEMBERSHIP_MATRIX_BY_POOL:
            return INDEX_MEMBERSHIP_MATRIX_BY_POOL[self.pool]
        return f"ricequant_cn_eq_stock_universe_1d_{self.pool}_member"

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
            return normalize_index_order_book_id(self.index_code)
        pool = str(self.pool or "").strip()
        if not pool:
            return None
        key = pool.lower().replace("-", "_")
        if key in LEGACY_INDEX_ALIASES:
            return LEGACY_INDEX_ALIASES[key]
        if key.startswith(("index:", "rq_index:", "ricequant_index:", "gild_index:")):
            return normalize_index_order_book_id(pool)
        if "." in pool or pool.split(".")[0].isdigit():
            return normalize_index_order_book_id(pool)
        return None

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
        if self.member_dataset == RICEQUANT_INDEX_COMPONENT_DATASET:
            return self._extract_component_members(raw, targets, index_code)
        return self._extract_interval_members(raw, targets, index_code)

    @staticmethod
    def _extract_component_members(
        raw: pd.DataFrame,
        targets: list[str],
        index_code: str,
    ) -> dict[str, list[str]]:
        required = {"index_id", "secu_code", "date"}
        missing = required - set(raw.columns)
        if missing:
            raise ValueError(f"rq_cn_indx_component 缺字段: {sorted(missing)}")

        order_book_id = normalize_index_order_book_id(index_code)
        frame = raw.loc[:, ["index_id", "secu_code", "date"]].copy()
        frame["index_id"] = frame["index_id"].map(normalize_index_order_book_id)
        frame = frame[frame["index_id"] == order_book_id]
        if frame.empty:
            return {d: [] for d in targets}
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
        frame = frame.dropna(subset=["date", "secu_code"]).sort_values("date")
        code_style = default_code_style()
        result: dict[str, list[str]] = {}
        snapshot_dates = pd.DatetimeIndex(frame["date"].drop_duplicates().sort_values())
        for target in targets:
            t = pd.Timestamp(target).normalize()
            pos = snapshot_dates.searchsorted(t, side="right") - 1
            if pos < 0:
                result[target] = []
                continue
            snap = snapshot_dates[pos]
            active = frame[frame["date"] == snap]
            wind_codes = sorted({normalize_symbol(str(code), "stock") for code in active["secu_code"]})
            result[target] = [translate(code, code_style) for code in wind_codes]
        return result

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
        raw_code = normalize_index_order_book_id(index_code).split(".")[0].zfill(6)
        frame["indexcode"] = frame["indexcode"].astype(str).str.split(".").str[0].str.zfill(6)
        frame = frame[frame["indexcode"] == raw_code]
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
