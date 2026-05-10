from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="is_suspended",
    name="是否停牌",
    category="status",
    unit="标记值（1=是，0=否）",
    definition="当日股票是否处于停牌状态。",
    notes="可由 server21 `AShareTradingSuspension` 列表映射得到。",
)
