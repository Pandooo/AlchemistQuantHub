from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="float_mkt_cap",
    name="流通市值",
    category="scale",
    unit="元",
    definition="按流通股本计算的市值。",
    notes="真实数据模式下对应 float_v_df_*.pkl 宽表。",
)
