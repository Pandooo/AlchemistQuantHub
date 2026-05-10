from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_amount_l",
    name="大单净流入额",
    category="money_flow",
    unit="元",
    definition="单日大单净流入金额。",
    notes="可由 server21 `AShareMoneyFlow.S_MFD_INFLOW_LARGE_ORDER` 提供，缺失时退回大单买入额减卖出额。",
)
