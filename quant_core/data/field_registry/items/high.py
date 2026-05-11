from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="high",
    name="最高价",
    category="market",
    unit="元",
    definition="日度最高价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_high` 提供。",
)
