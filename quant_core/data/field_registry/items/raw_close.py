from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="raw_close",
    name="未复权收盘价",
    category="market",
    unit="元",
    definition="未复权口径的日度收盘价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_raw_close` 提供。",
)
