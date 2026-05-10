from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="citics_l1",
    name="中信一级行业",
    category="industry",
    unit="行业名称",
    definition="按交易日展开的中信一级行业分类名称矩阵。",
    notes="可由 server21 `Wind/AShare/CITICS_LEVEL1.INDUSTRIESNAME` 提供。",
    shape="date x symbol string matrix",
)
