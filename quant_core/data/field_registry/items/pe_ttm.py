from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="pe_ttm",
    name="TTM 市盈率",
    category="valuation",
    unit="倍",
    definition="最近十二个月归母净利润口径下的市盈率。",
    notes="真实数据模式下支持直接读取 pe_ttm.pkl，也兼容 pe_df_20050101.pkl 这类历史宽表命名。",
)
