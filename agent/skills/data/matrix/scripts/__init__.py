"""独立自包含、源无关的 Matrix 原子引擎。

零外部项目依赖、全相对导入，拷贝整个 ``matrix/`` skill 目录即可在任意机器开箱即用。

核心模块（共 9 个文件）:
- ``symbols.py`` : 证券代码 Wind 归一化与出口风格翻译
- ``pit.py``     : PIT 双轴契约校验、长/宽成形、事件快照与重采样
- ``store.py``   : 年块 + 水位年逐日分区 Parquet 原子存储
- ``manifest.py``: ``_manifest.json`` 唯一机器事实源、``save_pool`` / ``save_feature`` / ``load_universe_mask`` / 目录扫盘
- ``query.py``   : 源无关多根只读 ``MatrixAdapter``
- ``builder.py`` : 任意数据（DataFrame / Excel / CSV / Parquet / JSON）一键矩阵化
- ``cli.py``     : 独立自举命令行入口
"""

from __future__ import annotations

from . import store
from .builder import (
    BaseMatrix,
    MatrixBuilder,
    ingest_file,
    matrixify,
    prepare_pit_frame,
    read_tabular,
    run_matrix_script,
    scaffold_matrix_script,
)
from .manifest import (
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
from .pit import (
    PIT_INDEX,
    PITContractError,
    asof_resample_to_daily,
    build_event_state_snapshots,
    describe_pit,
    event_state_asof_to_calendar,
    event_state_at,
    event_state_snapshots_to_otv,
    is_pit_index,
    sparse_observation_asof_to_calendar,
    to_pit,
    validate_pit_frame,
    wide_to_pit,
)
from .query import MatrixAdapter
from .symbols import (
    VALID_CODE_STYLES,
    CodeStyle,
    default_code_style,
    normalize_columns,
    normalize_dict_columns,
    normalize_symbol,
    normalize_symbol_series,
    parse_asset_cat,
    resolve_code_style,
    translate,
    translate_columns,
    translate_index,
)

__all__ = [
    # storage
    "store",
    # symbols
    "CodeStyle",
    "VALID_CODE_STYLES",
    "normalize_symbol",
    "normalize_symbol_series",
    "normalize_columns",
    "normalize_dict_columns",
    "parse_asset_cat",
    "translate",
    "translate_columns",
    "translate_index",
    "default_code_style",
    "resolve_code_style",
    # pit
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
    # manifest / pool / feature / dynamic intersection
    "MANIFEST_FILENAME",
    "MANIFEST_SCHEMA_VERSION",
    "MAX_RECOMMENDED_NAME_LEN",
    "PARQUET_MANIFEST_KEY",
    "STANDARD_FILTER_ATOMS",
    "VALID_REGIONS",
    "VALID_ASSET_CLASSES",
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
    # query & build
    "BaseMatrix",
    "MatrixAdapter",
    "MatrixBuilder",
    "read_tabular",
    "prepare_pit_frame",
    "matrixify",
    "ingest_file",
    "run_matrix_script",
    "scaffold_matrix_script",
]
