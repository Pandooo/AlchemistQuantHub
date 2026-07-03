"""ricequant 日行情后复权派生 matrix (source_normalized, parent × adj_factor)。

声明式契约全量 class 化 (2026-07-03): 原 derived_auto_ready 契约
``ricequant_quote_1d_adj_price_derived`` 的 executor ``_build_derived_full`` 派生
逻辑真搬 — parent 价格 matrix (biz 塌缩) × 日度复权因子 (as-of 对齐到 parent 日历)
→ 长表 → OTV convert (ann==biz)。上游 2 个 matrix 均已 class 化, 拓扑构建可全链重放。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency
from quant_core.matrix.event_state import sparse_observation_asof_to_calendar
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns

_ADJ_FACTOR = "ricequant_cn_eq_stock_quote_1d_adj_factor"


def _single_index_by_biz(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex):
        out = df.copy()
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index))
        return out
    level = "biz_date" if "biz_date" in df.index.names else df.index.names[-1]
    out = df.copy()
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(level)))
    return out.sort_index()


class _QuoteAdjBase(BaseMatrix):
    """共享派生基类 (下划线开头 → 不被 MatrixClassRegistry 发现)。"""

    matrix_class = "source_normalized"
    source = "ricequant"
    author = "panyue"
    scope = "A 股全市场"
    adjusted = "后复权/复权因子口径"
    frequency = "1d"
    known_limitations = (
        "source_normalized matrix; parent and adjustment-factor matrices must be rebuilt first.",
    )

    # 子类只需覆盖: matrix_name / _parent
    _parent: str = ""

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if cls.__name__.startswith("_") or not cls._parent:
            return
        cls.matrix_source = f"derived adjusted price: {cls._parent} * {_ADJ_FACTOR}"
        cls.derivation = f"{cls._parent} * {_ADJ_FACTOR}"
        cls.transform_desc = (
            "source_normalized adjusted price derived from parent price matrix "
            "and daily adjustment-factor matrix"
        )
        cls.dependencies = (
            MatrixDependency(ref=cls._parent, ref_type="matrix"),
            MatrixDependency(ref=_ADJ_FACTOR, ref_type="matrix"),
        )

    def build(self, ctx):
        # 原 executor._make_derived_long + convert(OTV) 链真搬 (ann==biz=date)
        parent = _single_index_by_biz(ctx.load_matrix(self._parent, warn_stale=False))
        adj = _single_index_by_biz(ctx.load_matrix(_ADJ_FACTOR, warn_stale=False))
        aligned = sparse_observation_asof_to_calendar(adj, parent.index)
        common = parent.columns.intersection(aligned.columns)
        derived = parent[common] * aligned[common]
        try:
            stacked = derived.stack(future_stack=True).dropna()
        except TypeError:
            stacked = derived.stack(dropna=True)
        long = stacked.rename("value").reset_index()
        index_cols = [col for col in long.columns if col != "value"]
        long = long.rename(columns={index_cols[0]: "date", index_cols[1]: "symbol"})[
            ["date", "symbol", "value"]
        ]
        wide = OTVHandler().fit(
            long,
            {
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "symbol",
                "field": "value",
            },
        )
        return normalize_columns(wide, "stock")


class QuoteCloseAdjMatrix(_QuoteAdjBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_close_adj"
    _parent = "ricequant_cn_eq_stock_quote_1d_close"


class QuoteHighAdjMatrix(_QuoteAdjBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_high_adj"
    _parent = "ricequant_cn_eq_stock_quote_1d_high"


class QuoteLowAdjMatrix(_QuoteAdjBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_low_adj"
    _parent = "ricequant_cn_eq_stock_quote_1d_low"


class QuoteOpenAdjMatrix(_QuoteAdjBase):
    matrix_name = "ricequant_cn_eq_stock_quote_1d_open_adj"
    _parent = "ricequant_cn_eq_stock_quote_1d_open"
