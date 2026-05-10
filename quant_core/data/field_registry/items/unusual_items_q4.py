from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="unusual_items_q4",
    name="上年同期非经常性损益",
    category="fundamental",
    unit="元",
    definition="同比基准口径的非经常性损益。",
    notes="与 unusual_items 对应的上年同期字段。",
)
