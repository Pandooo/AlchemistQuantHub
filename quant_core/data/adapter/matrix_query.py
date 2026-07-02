# shim (2026-07-02): 实现已迁 quant_core.matrix.matrix_query; 本文件仅向后兼容, 新代码请用新路径。
from quant_core.matrix.matrix_query import *  # noqa: F401,F403

# 外部引用的私有名 (quant_core/factor/execute.py):
from quant_core.matrix.matrix_query import _otv_to_industry_dummy  # noqa: F401
