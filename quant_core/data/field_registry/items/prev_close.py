from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="prev_close",
    name="昨收价",
    category="market",
    unit="元",
    definition="复权口径的昨收价。",
    notes="真实数据模式下对应 adjpreclose_df_*.pkl 宽表。",
)
