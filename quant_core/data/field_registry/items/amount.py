from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="amount",
    name="成交额",
    category="market",
    unit="元",
    definition="日度成交额。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_amount` 提供。",
)
