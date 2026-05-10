from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_oper_cost_q4",
    name="上年同期营业总成本 TTM",
    category="fundamental",
    unit="元",
    definition="同比基准口径的营业总成本。",
    notes="用于同比利润率变化。",
)
