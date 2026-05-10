from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="vwap",
    name="VWAP",
    category="market",
    unit="元",
    definition="按成交额加权的日度均价。",
    notes="真实数据模式下对应 vwap_df_*.pkl 宽表。",
)
