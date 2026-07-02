"""quant_core.matrix — matrix 层公共入口。

两部分:
1. 稳定工具 (re-export ``quant_core.data.matrix``): MatrixAdapter / MatrixBuilder /
   MatrixBuildExecutor / MatrixUpdater / MatrixAuditor / delete_matrix 等 (消费不变)。
2. class-base 注册层 (本包新增): BaseMatrix 契约 + MatrixRunner + MatrixClassRegistry
   + meta_sync — git 层 ``matrix/<source>/*.py`` 声明式 matrix 的执行/发现底座。
"""

from quant_core.data.matrix import *  # noqa: F401,F403 — 稳定工具 re-export (向后兼容)
from quant_core.matrix.base import (  # noqa: E402
    BASE_MATRIX_CLASSES,
    BaseMatrix,
    MatrixDefinition,
    MatrixDependency,
    MatrixMetadata,
    MatrixOutput,
)
from quant_core.matrix.execute import (  # noqa: E402
    MatrixBuildContext,
    execute_matrix,
)
from quant_core.matrix.matrix_class_registry import (  # noqa: E402
    DEFAULT_MATRIX_ROOT,
    MatrixClassRegistry,
    MatrixEntry,
    find_matrix_file,
    load_matrix_classes,
    load_matrix_module,
    resolve_matrix_class,
)
from quant_core.matrix.meta_sync import (  # noqa: E402
    extract_matrix_meta,
    md_meta_from_matrix_class,
)
from quant_core.matrix.runner import MatrixRunner, matrix_topological_layers  # noqa: E402

__all__ = [
    "BASE_MATRIX_CLASSES",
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
