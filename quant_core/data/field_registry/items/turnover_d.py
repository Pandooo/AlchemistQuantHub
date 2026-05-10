from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="turnover_d",
    name="日换手率",
    category="liquidity",
    unit="比例值（0.1=10%）",
    definition="单日换手率。",
    notes="真实数据模式下对应 turnover_df_*.pkl 宽表。",
)
