from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="free_turnover_d",
    name="自由流通日换手率",
    category="liquidity",
    unit="比例值（0.1=10%）",
    definition="按自由流通股口径计算的单日换手率。",
    notes="可由 server21 `AShareEODDerivativeIndicator.S_DQ_FREETURNOVER` 直接提供。",
)
