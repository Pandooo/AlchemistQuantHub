from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="vwap",
    name="VWAP",
    category="market",
    unit="元",
    definition="按成交额加权的日度均价。",
    notes="通过 matrix 层 `gild_cn_eq_index_quote_1d_vwap` 提供。",
)
