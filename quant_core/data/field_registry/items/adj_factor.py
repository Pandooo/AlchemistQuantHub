from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="adj_factor",
    name="复权因子",
    category="market",
    unit="无量纲",
    definition="价格与成交量复权使用的日度复权因子。",
    notes="真实数据模式下对应 adjfactor_df_*.pkl 宽表。",
)
