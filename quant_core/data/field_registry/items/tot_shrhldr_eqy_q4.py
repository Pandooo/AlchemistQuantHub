from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_shrhldr_eqy_q4",
    name="上年同期股东权益",
    category="fundamental",
    unit="元",
    definition="同比基准口径的股东权益。",
    notes="用于计算 ROE_TTM_YOY。",
)
