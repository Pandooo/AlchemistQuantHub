"""ricequant universe membership matrix (source_normalized, class-base)。

考证源 (契约 builtin_universe_membership; 逻辑真搬进 build(), 不 import 落盘段):
``quant_core/data/universe_membership.py`` 的 ``build_all_market_membership_matrix`` /
``build_index_membership_matrix``。其 frame 生成段 (``all_market_events`` /
``index_component_events`` / ``load_calendar``) 是 quant_core 公共 helper — 保留不动,
本文件直接 import 调用; 落盘段 (``convert_membership_events`` → ``build_from_raw``) 的
OTV pivot + 日历 as-of 用同一实现 (``OTVHandler.fit`` + ``normalize_columns``) 在
build() 内显式内联, 产物与旧路径逐字节一致。

4 个产物 (共享 _UniverseMembershipBase):
- ricequant_cn_eq_stock_universe_1d_all_market_member      ← raw cn_cs_instrument
- ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member ← raw cn_indx_component
- ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member
- ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member

parity 结论 (2026-07-02, 同当前 raw / 同日历锚): build_membership_matrix_by_name ==
新类, 4 个产物均逐字节一致 (all_market 6413×5526 / 000300 6413×948 /
000905 6413×1803 / 000852 6413×2840)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.data.universe_membership import (
    all_market_events,
    index_component_events,
    load_calendar,
)
from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.form_handlers import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

_CAL_MATRIX = "ricequant_cn_eq_stock_quote_1d_close"

_COMPONENT_DEP = MatrixDependency(
    ref=".data/raw/ricequant/cn_indx_component",
    ref_type="raw",
    fields=("index_id", "secu_code", "date"),
)
_INDEX_INSTRUMENT_DEP = MatrixDependency(
    ref=".data/raw/ricequant/cn_indx_instrument",
    ref_type="raw",
    fields=("order_book_id", "symbol", "abbrev_symbol", "status", "exchange"),
)
_CAL_DEP = MatrixDependency(ref=_CAL_MATRIX, ref_type="matrix")


class _UniverseMembershipBase(BaseMatrix):
    """共享落盘配方: 事件长表 → OTV pivot → 交易日历 backward as-of + fillna(0)。"""

    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    scope = "A股全市场"
    adjusted = "不复权"
    frequency = "1d"

    def _events(self, ctx) -> pd.DataFrame:
        raise NotImplementedError

    def build(self, ctx):
        events = self._events(ctx)
        calendar = load_calendar(project_root=ctx.project_root, matrix_root=ctx.matrix_root)
        fitted = OTVHandler().fit(
            events,
            {
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "secu_code",
                "field": "member",
                "calendar_dates": calendar,
                "fill_value": 0.0,
            },
        )
        return normalize_columns(fitted, parse_asset_cat(self.matrix_name))


class AllMarketMemberMatrix(_UniverseMembershipBase):
    matrix_name = "ricequant_cn_eq_stock_universe_1d_all_market_member"
    matrix_source = "ricequant.cn_cs_instrument — listed_date/de_listed_date"
    transform_desc = (
        "all-market OTV membership: listed_date=1, de_listed_date=0 "
        "→ trading-calendar as-of → date × symbol 0/1"
    )
    derivation = (
        "source_normalized: cn_cs_instrument listed_date→enter(1) / de_listed_date→exit(0) "
        "事件长表 → OTV pivot → 交易日历 backward as-of + fillna(0) → date × symbol 0/1 "
        f"(日历锚 {_CAL_MATRIX})"
    )
    known_limitations = (
        "米筐 cn_cs_instrument 不含北交所",
        f"日历锚使用 {_CAL_MATRIX}",
        "de_listed_date=0000-00-00 按仍在市处理",
    )
    dependencies = (
        MatrixDependency(
            ref=".data/raw/ricequant/cn_cs_instrument",
            ref_type="raw",
            fields=("order_book_id", "secu_code", "listed_date", "de_listed_date", "status"),
        ),
        _CAL_DEP,
    )

    def _events(self, ctx) -> pd.DataFrame:
        instrument_raw = ctx.load_raw(self.dependencies[0], unique_key=("order_book_id",))
        return all_market_events(instrument_raw)


class _IndexMemberBase(_UniverseMembershipBase):
    """指数成分 membership 共享装载: cn_indx_component 快照 diff → enter/exit 事件。"""

    transform_desc = (
        "per-index OTV membership: component snapshots → diff events "
        "(enter=1, exit=0) → trading-calendar as-of → date × symbol 0/1"
    )
    derivation = (
        "source_normalized: cn_indx_component 逐指数完整成分快照 → 相邻快照 diff 事件 "
        "(enter=1 / exit=0) → OTV pivot → 交易日历 backward as-of + fillna(0) → 0/1 "
        f"(日历锚 {_CAL_MATRIX})"
    )
    known_limitations = (
        "每个 RiceQuant index_components 采样日按完整成分截面解释",
        "若 raw 采样不是日频, 调仓日内变更以最近一次可见快照为准",
        f"日历锚使用 {_CAL_MATRIX}",
        "每个 RiceQuant 指数代码单独落 matrix, 不生成 index × symbol OOTV 超宽表",
    )
    dependencies = (_COMPONENT_DEP, _INDEX_INSTRUMENT_DEP, _CAL_DEP)

    _index_obid = ""

    def _events(self, ctx) -> pd.DataFrame:
        component_raw = ctx.load_raw(
            self.dependencies[0], unique_key=("secu_code", "index_id", "date")
        )
        instruments = ctx.load_raw(self.dependencies[1], unique_key=("order_book_id",))
        return index_component_events(component_raw, self._index_obid, instruments=instruments)


class Index000300MemberMatrix(_IndexMemberBase):
    matrix_name = "ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member"
    matrix_source = "ricequant.cn_indx_component — 沪深300 000300.XSHG"
    scope = "A股 沪深300 (000300.XSHG) 历史成分"
    _index_obid = "000300.XSHG"


class Index000905MemberMatrix(_IndexMemberBase):
    matrix_name = "ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member"
    matrix_source = "ricequant.cn_indx_component — 中证500 000905.XSHG"
    scope = "A股 中证500 (000905.XSHG) 历史成分"
    _index_obid = "000905.XSHG"


class Index000852MemberMatrix(_IndexMemberBase):
    matrix_name = "ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member"
    matrix_source = "ricequant.cn_indx_component — 中证1000 000852.XSHG"
    scope = "A股 中证1000 (000852.XSHG) 历史成分"
    _index_obid = "000852.XSHG"
