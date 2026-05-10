from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_profit_cs",
    name="扣非归母净利润 TTM",
    category="fundamental",
    unit="元",
    definition="TTM 扣非归母净利润。",
    notes="和 unusual_items 一起用于构造盈利质量与成长因子。",
)
