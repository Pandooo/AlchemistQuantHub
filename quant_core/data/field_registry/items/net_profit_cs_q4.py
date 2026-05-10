from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="net_profit_cs_q4",
    name="上年同期扣非归母净利润 TTM",
    category="fundamental",
    unit="元",
    definition="同比基准口径的 TTM 扣非归母净利润。",
    notes="用于计算 NP_TTM_YOY 等同比成长因子。",
)
