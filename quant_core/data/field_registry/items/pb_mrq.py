from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="pb_mrq",
    name="MRQ 市净率",
    category="valuation",
    unit="倍",
    definition="最近一个报告期口径的市净率。",
    notes="价值因子通常会先做倒数转换为 BP。",
)
