"""quant_core.matrix — matrix 层唯一公共入口。

2026-07-02 起, 原 ``quant_core.data.matrix`` (标准增删改查/CLI) 与
``quant_core.data.adapter`` 的 matrix 部分 (raw_to_matrix / form_handlers /
catalog / governance / PIT query / md_generator 等) 物理统一收束于本包;
旧路径保留为兼容 shim (re-export), 新代码一律使用 ``quant_core.matrix``。
(``quant_core.data.adapter.cache_writer`` 属 cache 域, 留守未迁。)

两部分:
1. 稳定工具: MatrixAdapter / MatrixBuilder / MatrixBuildExecutor / MatrixUpdater /
   MatrixAuditor / delete_matrix / raw_to_matrix / form_handlers 等 (消费不变)。
2. class-base 注册层: BaseMatrix 契约 + MatrixRunner + MatrixClassRegistry
   + meta_sync — git 层 ``matrix/<source>/*.py`` 声明式 matrix 的执行/发现底座。

注: ``BASE_MATRIX_CLASSES`` 本包导出 class-base 契约版 (``base.py``, tuple);
governance 校验版 (set) 请从 ``quant_core.matrix.matrix_governance`` 显式引用
(旧路径 ``quant_core.data.matrix`` / ``quant_core.data.adapter`` shim 仍保持 set 语义)。
"""

from quant_core.matrix.auditor import MatrixAuditFinding, MatrixAuditor, MatrixAuditReport
from quant_core.matrix.base import (
    BASE_MATRIX_CLASSES,
    BaseMatrix,
    MatrixDefinition,
    MatrixDependency,
    MatrixMetadata,
    MatrixOutput,
)
from quant_core.matrix.builder import MatrixBuilder
from quant_core.matrix.catalog_builder import (
    rebuild as rebuild_catalog,
)
from quant_core.matrix.catalog_builder import (
    rebuild_temp as rebuild_temp_catalog,
)
from quant_core.matrix.delete import (
    MatrixDeleteError,
    MatrixDeletePlan,
    MatrixDeleter,
    MatrixDeleteResult,
    delete_matrix,
)
from quant_core.matrix.ensure import MatrixEnsureError, MatrixEnsureResult, ensure_matrix
from quant_core.matrix.execute import MatrixBuildContext, execute_matrix
from quant_core.matrix.executor import (
    MatrixBuildError,
    MatrixBuildExecutor,
    MatrixBuildRegistry,
    MatrixBuildResult,
)
from quant_core.matrix.matrix_catalog import MatrixCatalog, TempMatrixCatalog
from quant_core.matrix.matrix_class_registry import (
    DEFAULT_MATRIX_ROOT,
    MatrixClassRegistry,
    MatrixEntry,
    find_matrix_file,
    load_matrix_classes,
    load_matrix_module,
    resolve_matrix_class,
)
from quant_core.matrix.matrix_governance import (
    TEMP_MATRIX_CLASS,
    MatrixAdmissionError,
    MatrixGovernanceError,
    TempMatrixMissing,
    TempMatrixStale,
    default_temp_matrix_root,
    is_temp_matrix_name,
    validate_matrix_admission,
)
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.meta_sync import extract_matrix_meta, md_meta_from_matrix_class
from quant_core.matrix.runner import MatrixRunner, matrix_topological_layers
from quant_core.matrix.sync import MatrixSyncResult, post_matrix_operation

__all__ = [
    # ── 稳定工具 (原 quant_core.data.matrix 导出) ────────────────────────────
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
    # ── class-base 注册层 ────────────────────────────────────────────────────
    "BaseMatrix",
    "MatrixBuildContext",
    "MatrixClassRegistry",
    "MatrixDefinition",
    "MatrixDependency",
    "MatrixEntry",
    "MatrixMetadata",
    "MatrixOutput",
    "MatrixRunner",
    "DEFAULT_MATRIX_ROOT",
    "execute_matrix",
    "extract_matrix_meta",
    "find_matrix_file",
    "load_matrix_classes",
    "load_matrix_module",
    "matrix_topological_layers",
    "md_meta_from_matrix_class",
    "resolve_matrix_class",
]
