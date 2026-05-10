from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="buy_amount_xl",
    name="超大单买入额",
    category="money_flow",
    unit="元",
    definition="单日超大单买入成交金额。",
    notes="可由 server21 `AShareMoneyFlow.BUY_VALUE_EXLARGE_ORDER` 直接提供。",
)
