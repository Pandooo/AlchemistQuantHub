"""quant_core.data.field_registry — 数据字段语义表 (DataFieldSpec)。

字段一目了然: code / name / category / unit / frequency / shape / definition / notes / matrix_name。
matrix_name 是 AQH 中 matrix 命名规范的目标 (close → tushare_cn_eq_index_quote_1d_close 之类), 由 agent 在 catalog 中维护。

来源: CyberQuant src/factor_runtime/data_fields/ 物理迁移 + P11 改造 (去 cyberquant 字眼, import → quant_core)。
"""

from quant_core.data.field_registry.registry import (
    VISIBLE_DATA_FIELD_CODES,
    get_data_field_spec,
    list_all_data_field_specs,
    list_data_field_specs,
)
from quant_core.data.field_registry.spec import DataFieldSpec

__all__ = [
    "DataFieldSpec",
    "get_data_field_spec",
    "list_data_field_specs",
    "list_all_data_field_specs",
    "VISIBLE_DATA_FIELD_CODES",
]
