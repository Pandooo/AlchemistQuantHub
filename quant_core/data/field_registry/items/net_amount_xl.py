from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_amount_xl",
    name="超大单净流入额",
    category="money_flow",
    unit="元",
    definition="单日超大单净流入金额。",
    notes="可由 server21 超大单买入额减卖出额计算，若源表存在直接净流入字段可优先使用。",
)
