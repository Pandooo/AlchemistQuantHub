from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="tot_oper_cost",
    name="营业总成本 TTM",
    category="fundamental",
    unit="元",
    definition="TTM 营业总成本。",
    notes="与 tot_oper_rev 一起构造毛利率。",
)
