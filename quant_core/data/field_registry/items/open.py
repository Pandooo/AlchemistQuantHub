from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="open",
    name="开盘价",
    category="market",
    unit="元",
    definition="复权口径的日度开盘价。",
    notes="真实数据模式下对应 open_df_*.pkl 宽表。",
)
