from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_assets",
    name="总资产",
    category="fundamental",
    unit="元",
    definition="TTM 口径总资产。",
    notes="用于计算 ROA。",
)
