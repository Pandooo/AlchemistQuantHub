from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_assets_q4",
    name="上年同期总资产",
    category="fundamental",
    unit="元",
    definition="同比基准口径的总资产。",
    notes="用于计算 ROA_TTM_YOY。",
)
