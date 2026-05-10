from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_oper_rev",
    name="营业总收入 TTM",
    category="fundamental",
    unit="元",
    definition="TTM 营业总收入。",
    notes="用于营业收入增速和利润率类指标。",
)
