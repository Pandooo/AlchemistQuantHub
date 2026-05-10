from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="cash_dividend_per_share_pre_tax",
    name="每股税前现金分红",
    category="dividend",
    unit="元/股",
    definition="最近一年每股税前现金分红累计值。",
    notes="可由 server21 `AShareDividend.CASH_DVD_PER_SH_PRE_TAX` 聚合得到。",
)
