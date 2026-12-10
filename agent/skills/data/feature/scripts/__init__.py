"""独立自包含、源无关的 Feature（特征集/离线张量包）原子读写引擎。

零外部项目依赖、零跨 skill 依赖、全相对导入，拷贝整个 ``feature/`` 目录即可分发给同事开箱即用。
"""

from __future__ import annotations

from .builder import (
    BaseFeature,
    FeatureTensorBuild,
    PanelLayout,
    build_tensor_pack_from_frames,
    ingest_feature,
    read_tabular,
    run_feature_script,
    save_feature,
    scaffold_feature_script,
)
from .manifest import (
    MANIFEST_FILENAME,
    MANIFEST_SCHEMA_VERSION,
    MAX_RECOMMENDED_NAME_LEN,
    PARQUET_MANIFEST_KEY,
    AssetStatus,
    FeatureContract,
    FeatureLineage,
    FeatureManifest,
    FeatureState,
    append_watermark,
    load_feature_manifest,
    rebuild_feature_catalog,
    scan_feature_manifests,
    validate_feature_name,
)
from .reader import FeatureReader, TensorPack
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
    "FeatureContract",
    "FeatureState",
    "FeatureLineage",
    "FeatureManifest",
    "validate_feature_name",
    "load_feature_manifest",
    "append_watermark",
    "scan_feature_manifests",
    "rebuild_feature_catalog",
    "PanelLayout",
    "FeatureTensorBuild",
    "read_tabular",
    "build_tensor_pack_from_frames",
    "save_feature",
    "ingest_feature",
    "BaseFeature",
    "run_feature_script",
    "scaffold_feature_script",
    "TensorPack",
    "FeatureReader",
]
