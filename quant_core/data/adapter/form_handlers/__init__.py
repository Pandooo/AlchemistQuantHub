"""5 形态 raw → matrix handler。

统一接口:
- fit(raw_df, spec) -> matrix_df
- validate(matrix_df) -> None (raise on shape mismatch)
- write(matrix_df, name, root=".data/matrix") -> Path
- form: ClassVar
"""

from quant_core.data.adapter.form_handlers.ootv_handler import OOTVHandler
from quant_core.data.adapter.form_handlers.otiv_handler import OTIVHandler
from quant_core.data.adapter.form_handlers.ottv_handler import OTTVHandler
from quant_core.data.adapter.form_handlers.otv_handler import OTVHandler
from quant_core.data.adapter.form_handlers.ov_handler import OVHandler

HANDLERS = {
    "OV": OVHandler,
    "OTV": OTVHandler,
    "OOTV": OOTVHandler,
    "OTTV": OTTVHandler,
    "OTIV": OTIVHandler,
}

__all__ = ["OVHandler", "OTVHandler", "OOTVHandler", "OTTVHandler", "OTIVHandler", "HANDLERS"]
