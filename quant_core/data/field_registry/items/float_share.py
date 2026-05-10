from __future__ import annotations

from ..common import raw_field_spec


FIELD = raw_field_spec(
    code="float_share",
    name="流通股本",
    category="share",
    unit="股",
    definition="当日流通股本。",
    notes="可由 server21 `AShareCapitalization.FLOAT_SHR` 直接提供。",
)
