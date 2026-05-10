from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_oper_rev_q4",
    name="上年同期营业总收入 TTM",
    category="fundamental",
    unit="元",
    definition="同比基准口径的营业总收入。",
    notes="用于 OP_TTM_YOY 等成长因子。",
)
