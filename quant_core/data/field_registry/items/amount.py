from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="amount",
    name="成交额",
    category="market",
    unit="元",
    definition="日度成交额。",
    notes="真实数据模式下对应 amount_df_*.pkl 宽表。",
)
