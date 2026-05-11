from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="prev_close",
    name="昨收价",
    category="market",
    unit="元",
    definition="复权口径的昨收价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_prev_close` 提供。",
)
