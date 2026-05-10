from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="free_float_mkt_cap",
    name="自由流通市值",
    category="scale",
    unit="元",
    definition="按自由流通股本计算的市值。",
    notes="真实数据模式下对应 free_float_v_df_*.pkl 宽表。",
)
