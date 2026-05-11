from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="low",
    name="最低价",
    category="market",
    unit="元",
    definition="日度最低价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_low` 提供。",
)
