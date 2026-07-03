# shim (2026-07-02): 实现已迁 quant_core.matrix; 本文件仅向后兼容, 新代码请用新路径。
# ruff: noqa: F403, F405 — shim 依赖 star re-export, __all__ 名单由 quant_core.matrix 保证
"""Deprecated shim — matrix 层实现已统一迁至 ``quant_core.matrix``。

本包 (含各子模块 ``quant_core.data.matrix.<mod>``) 仅保留 re-export 以兼容
存量 import; 新代码请直接使用 ``quant_core.matrix``。
"""

from quant_core.matrix import *  # noqa: F401,F403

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
    "MatrixAdmissionError",
    "MatrixGovernanceError",
    "TempMatrixMissing",
    "TempMatrixStale",
    "default_temp_matrix_root",
    "is_temp_matrix_name",
    "validate_matrix_admission",
]
