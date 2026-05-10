from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="volume",
    name="成交量",
    category="market",
    unit="股",
    definition="日度成交量。",
    notes="真实数据模式下对应 volume_df_*.pkl 宽表。",
)
