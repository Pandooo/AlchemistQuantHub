from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="sell_amount_xl",
    name="超大单卖出额",
    category="money_flow",
    unit="元",
    definition="单日超大单卖出成交金额。",
    notes="可由 server21 `AShareMoneyFlow.SELL_VALUE_EXLARGE_ORDER` 直接提供。",
)
