from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="adj_factor",
    name="复权因子",
    category="market",
    unit="无量纲",
    definition="价格与成交量复权使用的日度复权因子。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_adj_factor` 提供。",
)
