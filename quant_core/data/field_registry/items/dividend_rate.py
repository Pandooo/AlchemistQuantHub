from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="dividend_rate",
    name="股息率",
    category="valuation",
    unit="比例值（0.1=10%）",
    definition="最近四个季度预案分红金额与总市值的比值。",
    notes="对应原型中的 DIVIDEND_RATE。",
)
