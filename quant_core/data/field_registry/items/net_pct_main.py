from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_pct_main",
    name="主力净流入占比",
    category="money_flow",
    unit="比例值（0.1=10%）",
    definition="单日主力净流入额占成交金额的比例。",
    notes="可由 server21 `AShareMoneyFlow.NET_INFLOW_RATE_VALUE` 直接提供。",
)
