"""独立自包含、源无关的 Pool（股票池/研究域）原子读写引擎。

零外部项目依赖、零跨 skill 依赖、全相对导入，拷贝整个 ``pool/`` 目录即可分发给同事开箱即用。
"""

from __future__ import annotations

from .builder import (
    BasePool,
    PoolInputFormat,
    ingest_pool,
    intervals_to_pool_mask,
    prepare_pool_frame,
    read_tabular,
    run_pool_script,
    save_pool,
    scaffold_pool_script,
)
from .manifest import (
    MANIFEST_FILENAME,
    MANIFEST_SCHEMA_VERSION,
    MAX_RECOMMENDED_NAME_LEN,
    PARQUET_MANIFEST_KEY,
    AssetStatus,
    PoolContract,
    PoolLineage,
    PoolManifest,
    PoolState,
    append_watermark,
    load_pool_manifest,
    rebuild_pool_catalog,
    scan_pool_manifests,
    validate_pool_name,
)
from .reader import PoolReader, load_universe_mask
from .symbols import (
    VALID_CODE_STYLES,
    CodeStyle,
    default_code_style,
    normalize_columns,
    normalize_symbol,
    normalize_symbol_series,
    resolve_code_style,
    translate,
    translate_columns,
)

__all__ = [
    "CodeStyle",
    "VALID_CODE_STYLES",
    "normalize_symbol",
    "normalize_symbol_series",
    "normalize_columns",
    "translate",
    "translate_columns",
    "default_code_style",
    "resolve_code_style",
    "MANIFEST_FILENAME",
    "MANIFEST_SCHEMA_VERSION",
    "MAX_RECOMMENDED_NAME_LEN",
    "PARQUET_MANIFEST_KEY",
    "AssetStatus",
    "PoolContract",
    "PoolState",
    "PoolLineage",
    "PoolManifest",
    "validate_pool_name",
    "load_pool_manifest",
    "append_watermark",
    "scan_pool_manifests",
    "rebuild_pool_catalog",
    "PoolInputFormat",
    "read_tabular",
    "intervals_to_pool_mask",
    "prepare_pool_frame",
    "save_pool",
    "ingest_pool",
    "BasePool",
    "run_pool_script",
    "scaffold_pool_script",
    "PoolReader",
    "load_universe_mask",
]
