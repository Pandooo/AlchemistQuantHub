from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_amount_main",
    name="主力净流入额",
    category="money_flow",
    unit="元",
    definition="单日主力净流入金额。",
    notes="可由 server21 `AShareMoneyFlow.S_MFD_INFLOW` 直接提供。",
)
