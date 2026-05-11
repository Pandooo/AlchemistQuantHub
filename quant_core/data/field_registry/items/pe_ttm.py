from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="pe_ttm",
    name="TTM 市盈率",
    category="valuation",
    unit="倍",
    definition="最近十二个月归母净利润口径下的市盈率。",
    notes="通过 matrix 层 `gild_cn_eq_misc_1d_pe_ttm` 提供 (滚动 TTM PE)。",
)
