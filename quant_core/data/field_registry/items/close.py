from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="close",
    name="收盘价",
    category="market",
    unit="元",
    definition="复权口径的日度收盘价。",
    notes="真实数据模式下对应 price_df_*.pkl 宽表。",
)
