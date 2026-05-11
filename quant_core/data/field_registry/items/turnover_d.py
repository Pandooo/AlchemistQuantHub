from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="turnover_d",
    name="日换手率",
    category="liquidity",
    unit="比例值（0.1=10%）",
    definition="单日换手率。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_turnover_d` 提供。",
)
