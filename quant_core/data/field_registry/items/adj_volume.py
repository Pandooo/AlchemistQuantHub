from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="adj_volume",
    name="复权成交量",
    category="market",
    unit="股（复权口径）",
    definition="复权口径的日度成交量。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_adj_volume` 提供。",
)
