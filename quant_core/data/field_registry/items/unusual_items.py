from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="unusual_items",
    name="非经常性损益",
    category="fundamental",
    unit="元",
    definition="TTM 非经常性损益。",
    notes="在原型里用于从净利润中扣除一次性项目。",
)
