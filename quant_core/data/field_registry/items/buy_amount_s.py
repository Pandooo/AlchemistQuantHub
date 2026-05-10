from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="buy_amount_s",
    name="小单买入额",
    category="money_flow",
    unit="元",
    definition="单日小单买入成交金额。",
    notes="可由 server21 `AShareMoneyFlow.BUY_VALUE_SMALL_ORDER` 直接提供。",
)
