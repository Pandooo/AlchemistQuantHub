from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="open",
    name="开盘价",
    category="market",
    unit="元",
    definition="复权口径的日度开盘价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_open` 提供。",
)
