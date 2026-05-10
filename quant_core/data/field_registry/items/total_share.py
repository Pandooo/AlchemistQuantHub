from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="total_share",
    name="总股本",
    category="share",
    unit="股",
    definition="当日总股本。",
    notes="可由 server21 `AShareCapitalization.TOT_SHR` 直接提供。",
)
