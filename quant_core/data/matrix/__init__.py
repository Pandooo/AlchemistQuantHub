# shim (2026-07-02): 实现已迁 quant_core.matrix; 本文件仅向后兼容, 新代码请用新路径。
# ruff: noqa: F403, F405 — shim 依赖 star re-export, __all__ 名单由 quant_core.matrix 保证
"""Deprecated shim — matrix 层实现已统一迁至 ``quant_core.matrix``。

本包 (含各子模块 ``quant_core.data.matrix.<mod>``) 仅保留 re-export 以兼容
存量 import; 新代码请直接使用 ``quant_core.matrix``。
"""

from quant_core.matrix import *  # noqa: F401,F403

# 旧路径语义保持: 本包历史导出 governance 校验版 BASE_MATRIX_CLASSES (set);
# quant_core.matrix 包级导出的是 class-base 契约版 (tuple), 此处显式覆盖回旧语义。
from quant_core.matrix.matrix_governance import BASE_MATRIX_CLASSES, TEMP_MATRIX_CLASS  # noqa: F401

__all__ = [
    "MatrixAdapter",
    "MatrixBuilder",
    "MatrixUpdater",
    "MatrixAuditor",
    "MatrixCatalog",
    "TempMatrixCatalog",
    "MatrixAuditFinding",
    "MatrixAuditReport",
    "MatrixDeleteError",
    "MatrixDeletePlan",
    "MatrixDeleteResult",
    "MatrixDeleter",
    "delete_matrix",
    "MatrixBuildError",
    "MatrixBuildExecutor",
    "MatrixBuildRegistry",
    "MatrixBuildResult",
    "MatrixSyncResult",
    "post_matrix_operation",
    "ensure_matrix",
    "MatrixEnsureError",
    "MatrixEnsureResult",
    "rebuild_catalog",
    "rebuild_temp_catalog",
    "BASE_MATRIX_CLASSES",
    "TEMP_MATRIX_CLASS",
    "MatrixAdmissionError",
    "MatrixGovernanceError",
    "TempMatrixMissing",
    "TempMatrixStale",
    "default_temp_matrix_root",
    "is_temp_matrix_name",
    "validate_matrix_admission",
]
