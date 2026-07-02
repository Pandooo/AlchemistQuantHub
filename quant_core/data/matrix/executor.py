# shim (2026-07-02): 实现已迁 quant_core.matrix.executor; 本文件仅向后兼容, 新代码请用新路径。
from quant_core.matrix.executor import *  # noqa: F401,F403

# tests/外部脚本引用的旧私有名 re-export (quant_core.matrix.executor 中为 _ 前缀别名, import * 不覆盖):
from quant_core.matrix.executor import (  # noqa: F401
    _apply_derive_field,
    _apply_loader_ops,
    _apply_row_filters,
    _complete_snapshot_symbols,
    _loader_row_filters,
    _read_raw_files,
)
