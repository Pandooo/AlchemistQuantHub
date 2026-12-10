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

"""

from quant_core.matrix import store
from quant_core.matrix.asset_manifest import (
    MANIFEST_FILENAME,
    MANIFEST_SCHEMA_VERSION,
    PARQUET_MANIFEST_KEY,
    STANDARD_FILTER_ATOMS,
    AssetContract,
    AssetLineage,
    AssetState,
    DataAssetManifest,
    append_watermark,
    load_asset_manifest,
    load_universe_mask,
    rebuild_asset_catalog,
    save_feature,
    save_pool,
    scan_asset_manifests,
    validate_asset_name,
    write_matrix_manifest,
)
from quant_core.matrix.auditor import MatrixAuditFinding, MatrixAuditor, MatrixAuditReport
from quant_core.matrix.base import (
    BaseMatrix,
    MatrixDefinition,
    MatrixDependency,
    MatrixFrameStream,
    MatrixMetadata,
    MatrixOutput,
)
from quant_core.matrix.builder import MatrixBuilder
from quant_core.matrix.catalog_builder import (
    rebuild as rebuild_catalog,
)
from quant_core.matrix.cloud_sources import (
    LakebaseFileSource,
    PolarDBConfig,
    PolarDBSource,
    validate_readonly_sql,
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
from quant_core.matrix.matrix_catalog import MatrixCatalog
from quant_core.matrix.matrix_class_registry import (
    DEFAULT_MATRIX_ROOT,
    MatrixClassRegistry,
    MatrixEntry,
    find_matrix_file,
    load_matrix_classes,
    load_matrix_module,
    resolve_matrix_class,
)
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.meta_sync import extract_matrix_meta, md_meta_from_matrix_class
from quant_core.matrix.preload import (
    MatrixPreloadBuildError,
    MatrixPreloadBundle,
    MatrixPreloadError,
    MatrixPreloadFrameSemantics,
    MatrixPreloadIdentityError,
    MatrixPreloadIntegrityError,
    MatrixPreloadUnsupportedDtypeError,
    cleanup_matrix_preload_bundle,
    validate_matrix_preload_bundle,
)
from quant_core.matrix.runner import MatrixRunner, matrix_topological_layers
from quant_core.matrix.sync import MatrixSyncResult, post_matrix_operation

__all__ = [
    # ── 目录式单日存储层 (2026-07 存储改造) ─────────────────────────────────
    "store",
    # ── 统一标准数据资产 Manifest / 原子落盘 / 动态交集 (matrix/pools/features) ──
    "MANIFEST_FILENAME",
    "MANIFEST_SCHEMA_VERSION",
    "PARQUET_MANIFEST_KEY",
    "STANDARD_FILTER_ATOMS",
    "AssetContract",
    "AssetLineage",
    "AssetState",
    "DataAssetManifest",
    "append_watermark",
    "load_asset_manifest",
    "load_universe_mask",
    "rebuild_asset_catalog",
    "save_feature",
    "save_pool",
    "scan_asset_manifests",
    "validate_asset_name",
    "write_matrix_manifest",
    # ── 稳定工具 (原 quant_core.data.matrix 导出) ────────────────────────────
    "MatrixAdapter",
    "PolarDBConfig",
    "PolarDBSource",
    "LakebaseFileSource",
    "validate_readonly_sql",
    "MatrixPreloadBundle",
    "MatrixPreloadError",
    "MatrixPreloadFrameSemantics",
    "MatrixPreloadBuildError",
    "MatrixPreloadIntegrityError",
    "MatrixPreloadIdentityError",
    "MatrixPreloadUnsupportedDtypeError",
    "validate_matrix_preload_bundle",
    "cleanup_matrix_preload_bundle",
    "MatrixBuilder",
    "MatrixUpdater",
    "MatrixAuditor",
    "MatrixCatalog",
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
    # ── class-base 注册层 ────────────────────────────────────────────────────
    "BaseMatrix",
    "MatrixBuildContext",
    "MatrixClassRegistry",
    "MatrixDefinition",
    "MatrixDependency",
    "MatrixFrameStream",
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
