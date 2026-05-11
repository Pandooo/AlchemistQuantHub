from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="total_mkt_cap",
    name="总市值",
    category="scale",
    unit="元",
    definition="总股本乘价格后的总市值。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_total_mkt_cap` 提供。",
)
