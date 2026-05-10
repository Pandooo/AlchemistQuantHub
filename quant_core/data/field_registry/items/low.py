from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="low",
    name="最低价",
    category="market",
    unit="元",
    definition="日度最低价。",
    notes="真实数据模式下对应 low_df_*.pkl 宽表。",
)
