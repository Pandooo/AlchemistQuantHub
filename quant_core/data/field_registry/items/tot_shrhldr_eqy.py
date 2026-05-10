from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_shrhldr_eqy",
    name="股东权益",
    category="fundamental",
    unit="元",
    definition="归属于母公司股东的权益。",
    notes="用于计算 ROE。",
)
