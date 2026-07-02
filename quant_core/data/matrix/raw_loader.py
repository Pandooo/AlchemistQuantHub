# shim (2026-07-02): 实现已迁 quant_core.matrix.raw_loader; 本文件仅向后兼容, 新代码请用新路径。
from quant_core.matrix.raw_loader import *  # noqa: F401,F403

# 显式保底 (外部按名引用):
from quant_core.matrix.raw_loader import MatrixBuildError  # noqa: F401
