"""AQH 项目级 Matrix 治理与兼容入口。

分层职责：
- **通用原子原语**（代码归一化 / PIT 契约 / 分区 Parquet 存储 / ``_manifest.json`` / ``save_pool`` / ``save_feature`` / ``load_universe_mask`` / 任意表 ``matrixify`` & ``ingest_file``）复用独立可分发的 ``agent.skills.data.matrix.scripts``；
- **AQH 项目治理**（``BaseMatrix`` class-base 注册表、历史 ``.data/raw`` 5-form 管线、``StateIndex`` 同步、4 节 `.md`、`PolarDBSource`/`LakebaseFileSource`、`MatrixAdapter.for_lakebase()`）归本包管理；
- **回测 mmap 预加载加速**（``MatrixPreloadBundle``）归 ``quant_core.data.rqalpha_bridge.preload``（本包保留兼容再导出）。
"""

from __future__ import annotations

from agent.skills.data.matrix.scripts import (
    ingest_file,
    matrixify,
    prepare_pit_frame,
    read_tabular,
)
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
from quant_core.matrix import store
from quant_core.matrix.asset_manifest import (
    AQH_FORBIDDEN_PROJECT_TOKENS,
    MANIFEST_FILENAME,
    MANIFEST_SCHEMA_VERSION,
    MAX_RECOMMENDED_NAME_LEN,
    PARQUET_MANIFEST_KEY,
    STANDARD_FILTER_ATOMS,
    VALID_ASSET_CLASSES,
    VALID_REGIONS,
    VALID_VARIANTS,
    AssetContract,
    AssetLayer,
    AssetLineage,
    AssetState,
    AssetStatus,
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
from quant_core.matrix.catalog_builder import rebuild as rebuild_catalog
from quant_core.matrix.cloud_sources import (
    LakebaseFileSource,
    PolarDBConfig,
    PolarDBSource,
    validate_readonly_sql,
)
from quant_core.matrix.code_style import (
    CodeStyle,
    default_code_style,
    resolve_code_style,
    translate,
    translate_columns,
    translate_index,
)
from quant_core.matrix.delete import (
    MatrixDeleter,
    MatrixDeleteError,
    MatrixDeletePlan,
    MatrixDeleteResult,
    delete_matrix,
)
from quant_core.matrix.ensure import MatrixEnsureError, MatrixEnsureResult, ensure_matrix
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_asof_to_calendar,
    event_state_at,
    event_state_snapshots_to_otv,
    sparse_observation_asof_to_calendar,
)
from quant_core.matrix.executor import (
    MatrixBuildError,
    MatrixBuildExecutor,
    MatrixBuildRegistry,
    MatrixBuildResult,
)
from quant_core.matrix.matrix_catalog import MatrixCatalog
from quant_core.matrix.matrix_class_registry import MatrixClassRegistry, find_matrix_file
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.pit_contract import (
    PIT_INDEX,
    PITContractError,
    describe_pit,
    is_pit_index,
    to_pit,
    validate_pit_frame,
    wide_to_pit,
)
from quant_core.matrix.pit_resampler import asof_resample_to_daily
from quant_core.matrix.runner import MatrixRunner
from quant_core.matrix.symbol_normalize import (
    normalize_columns,
    normalize_dict_columns,
    normalize_symbol,
    normalize_symbol_series,
    parse_asset_cat,
)
from quant_core.matrix.sync import MatrixSyncResult, post_matrix_operation

__all__ = [
    # atomic primitives (reused from standalone matrix skill)
    "store",
    "read_tabular",
    "prepare_pit_frame",
    "matrixify",
    "ingest_file",
    "CodeStyle",
    "default_code_style",
    "resolve_code_style",
    "translate",
    "translate_columns",
    "translate_index",
    "normalize_symbol",
    "normalize_symbol_series",
    "normalize_columns",
    "normalize_dict_columns",
    "parse_asset_cat",
    "PIT_INDEX",
    "PITContractError",
    "is_pit_index",
    "validate_pit_frame",
    "to_pit",
    "wide_to_pit",
    "describe_pit",
    "build_event_state_snapshots",
    "event_state_snapshots_to_otv",
    "event_state_asof_to_calendar",
    "sparse_observation_asof_to_calendar",
    "event_state_at",
    "asof_resample_to_daily",
    "AQH_FORBIDDEN_PROJECT_TOKENS",
    "MANIFEST_FILENAME",
    "MANIFEST_SCHEMA_VERSION",
    "MAX_RECOMMENDED_NAME_LEN",
    "PARQUET_MANIFEST_KEY",
    "STANDARD_FILTER_ATOMS",
    "VALID_ASSET_CLASSES",
    "VALID_REGIONS",
    "VALID_VARIANTS",
    "AssetLayer",
    "AssetStatus",
    "AssetContract",
    "AssetState",
    "AssetLineage",
    "DataAssetManifest",
    "validate_asset_name",
    "save_pool",
    "save_feature",
    "write_matrix_manifest",
    "append_watermark",
    "load_asset_manifest",
    "scan_asset_manifests",
    "rebuild_asset_catalog",
    "load_universe_mask",
    # AQH governance & cloud sources
    "BaseMatrix",
    "MatrixDefinition",
    "MatrixDependency",
    "MatrixFrameStream",
    "MatrixMetadata",
    "MatrixOutput",
    "MatrixClassRegistry",
    "find_matrix_file",
    "MatrixRunner",
    "MatrixAdapter",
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
    "PolarDBConfig",
    "PolarDBSource",
    "LakebaseFileSource",
    "validate_readonly_sql",
    # rqalpha_bridge preload compatibility re-exports
    "MatrixPreloadBundle",
    "MatrixPreloadError",
    "MatrixPreloadFrameSemantics",
    "MatrixPreloadBuildError",
    "MatrixPreloadIntegrityError",
    "MatrixPreloadIdentityError",
    "MatrixPreloadUnsupportedDtypeError",
    "validate_matrix_preload_bundle",
    "cleanup_matrix_preload_bundle",
]
