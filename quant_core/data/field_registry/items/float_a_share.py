from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="float_a_share",
    name="流通A股本",
    category="share",
    unit="股",
    definition="当日流通 A 股股本。",
    notes="可由 server21 `AShareCapitalization.FLOAT_A_SHR` 直接提供。",
)
