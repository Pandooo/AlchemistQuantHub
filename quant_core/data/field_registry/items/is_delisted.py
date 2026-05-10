from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="is_delisted",
    name="退市标记",
    category="status",
    unit="0/1",
    definition="若股票当日已处于退市列表则为 1，否则为 0。",
    notes="可由 server21 `AShareDeList` 列表直接映射得到。",
)
