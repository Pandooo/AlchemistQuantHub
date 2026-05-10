from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_pct_xl",
    name="超大单净流入占比",
    category="money_flow",
    unit="比例值（0.1=10%）",
    definition="单日超大单净流入额占成交金额的比例。",
    notes="可由 server21 资金流向表直接提供，缺失时可用超大单净流入额 / 成交额计算。",
)
