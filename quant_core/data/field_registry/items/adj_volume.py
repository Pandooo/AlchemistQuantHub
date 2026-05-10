from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="adj_volume",
    name="复权成交量",
    category="market",
    unit="股（复权口径）",
    definition="复权口径的日度成交量。",
    notes="真实数据模式下对应 adjvolume_df_*.pkl 宽表。",
)
