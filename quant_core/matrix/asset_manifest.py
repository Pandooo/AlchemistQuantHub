"""AQH 项目级标准资产 Manifest 包装层 — 复用 ``agent.skills.data.matrix.scripts.manifest`` 原子原语。"""

from __future__ import annotations

from collections.abc import Iterable

from agent.skills.data.matrix.scripts.manifest import (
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
    validate_asset_name as _validate_asset_name,
    write_matrix_manifest,
)

#: AQH 项目私有禁用研究项目名（归项目治理层维护，不污染独立分发的 matrix skill）
AQH_FORBIDDEN_PROJECT_TOKENS: frozenset[str] = frozenset({
    "factorgcl",
    "prismvq",
    "prism_vq",
    "abcm",
    "diffdit",
})


def validate_asset_name(
    name: str,
    *,
    layer: AssetLayer,
    strict: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
) -> list[str]:
    """AQH 项目内命名校验：在通用 3 条硬底线基础上叠加 AQH 历史项目名禁词表。"""
    merged = set(AQH_FORBIDDEN_PROJECT_TOKENS)
    if forbidden_tokens is not None:
        merged.update(str(t) for t in forbidden_tokens)
    return _validate_asset_name(name, layer=layer, strict=strict, forbidden_tokens=merged)


__all__ = [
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
]
