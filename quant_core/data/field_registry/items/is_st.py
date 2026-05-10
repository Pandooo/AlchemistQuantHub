from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="is_st",
    name="ST 标记",
    category="status",
    unit="0/1",
    definition="若股票当日处于 ST / *ST 状态则为 1，否则为 0。",
    notes="可由 server21 `AShareST` 列表直接映射得到。",
)
