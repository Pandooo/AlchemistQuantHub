from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="high",
    name="最高价",
    category="market",
    unit="元",
    definition="日度最高价。",
    notes="真实数据模式下对应 high_df_*.pkl 宽表。",
)
