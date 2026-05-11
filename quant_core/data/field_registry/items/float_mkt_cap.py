from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="float_mkt_cap",
    name="流通市值",
    category="scale",
    unit="元",
    definition="按流通股本计算的市值。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_float_mkt_cap` 提供。",
)
