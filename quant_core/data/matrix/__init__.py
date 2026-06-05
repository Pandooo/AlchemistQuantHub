"""Stable matrix interface.

This package is the public matrix gate for applications and agents.  Existing
``quant_core.data.adapter`` modules remain the low-level implementation layer.
"""

from quant_core.data.adapter import (
    BASE_MATRIX_CLASSES,
    TEMP_MATRIX_CLASS,
    MatrixAdapter,
    MatrixAdmissionError,
    MatrixCatalog,
    MatrixGovernanceError,
    MatrixUpdater,
    TempMatrixCatalog,
    TempMatrixMissing,
    TempMatrixStale,
    default_temp_matrix_root,
    is_temp_matrix_name,
    rebuild_catalog,
    rebuild_temp_catalog,
    validate_matrix_admission,
)
from quant_core.data.matrix.auditor import MatrixAuditFinding, MatrixAuditReport, MatrixAuditor
from quant_core.data.matrix.builder import MatrixBuilder
from quant_core.data.matrix.delete import (
    MatrixDeleteError,
    MatrixDeletePlan,
    MatrixDeleteResult,
    MatrixDeleter,
    delete_matrix,
)
from quant_core.data.matrix.ensure import MatrixEnsureError, MatrixEnsureResult, ensure_matrix
from quant_core.data.matrix.executor import (
    MatrixBuildError,
    MatrixBuildExecutor,
    MatrixBuildRegistry,
    MatrixBuildResult,
)
from quant_core.data.matrix.sync import MatrixSyncResult, post_matrix_operation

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
