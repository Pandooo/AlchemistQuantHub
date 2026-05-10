from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="buy_amount_l",
    name="大单买入额",
    category="money_flow",
    unit="元",
    definition="单日大单买入成交金额。",
    notes="可由 server21 `AShareMoneyFlow.BUY_VALUE_LARGE_ORDER` 直接提供。",
)
