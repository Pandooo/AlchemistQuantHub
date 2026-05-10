from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="raw_close",
    name="未复权收盘价",
    category="market",
    unit="元",
    definition="未复权口径的日度收盘价。",
    notes="真实数据模式下对应 raw_price_df_*.pkl 宽表。",
)
