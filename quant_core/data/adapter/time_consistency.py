# shim (2026-07-02): 实现已迁 quant_core.matrix.time_consistency; 本文件仅向后兼容, 新代码请用新路径。
from quant_core.matrix.time_consistency import *  # noqa: F401,F403

# 外部脚本 (agent/skills/data/data-pipeline-update/scripts/lineage_scan.py, tests) 引用的私有名:
from quant_core.matrix.time_consistency import (  # noqa: F401
    _latest_mtime,
    _matrix_watermark,
    _raw_watermark,
)
