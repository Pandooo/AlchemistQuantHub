# shim (2026-07-02): matrix 部分实现已迁 quant_core.matrix; 本包仅向后兼容, 新代码请用新路径。
"""quant_core.data.adapter — 兼容 shim (matrix 部分已迁 ``quant_core.matrix``)。

- matrix 相关模块 (raw_to_matrix / matrix_updater / catalog_builder / matrix_catalog /
  time_consistency / matrix_query / event_state / md_generator / form_handlers/ 等)
  已于 2026-07-02 统一迁至 ``quant_core.matrix``; 本包各同名子模块保留 re-export。
- cache_writer (cache 域, 非 matrix) 留守本包, 仍为实现事实源。
"""

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.matrix.catalog_builder import (
    rebuild as rebuild_catalog,
)
from quant_core.matrix.catalog_builder import (
    rebuild_temp as rebuild_temp_catalog,
)
from quant_core.matrix.event_state import (
    build_event_state_snapshots,
    event_state_asof_to_calendar,
    event_state_at,
    event_state_snapshots_to_otv,
    sparse_observation_asof_to_calendar,
)
from quant_core.matrix.matrix_catalog import MatrixCatalog, TempMatrixCatalog
from quant_core.matrix.matrix_governance import (
    BASE_MATRIX_CLASSES,
    TEMP_MATRIX_CLASS,
    TEMP_MATRIX_NAME_HINT,
    MatrixAdmissionError,
    MatrixGovernanceError,
    TempMatrixMissing,
    TempMatrixStale,
    default_temp_matrix_root,
    is_temp_matrix_name,
    parse_temp_matrix_metadata,
    validate_matrix_admission,
)
from quant_core.matrix.matrix_query import MatrixAdapter
from quant_core.matrix.matrix_updater import MatrixUpdater
from quant_core.matrix.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)
from quant_core.matrix.raw_to_matrix import convert as raw_to_matrix
from quant_core.matrix.symbol_normalize import normalize_symbol
from quant_core.matrix.time_consistency import ConsistencyReport
from quant_core.matrix.time_consistency import check as check_consistency

__all__ = [
    "MatrixAdapter",
    "MatrixCatalog",
    "TempMatrixCatalog",
    "MatrixUpdater",
    "CacheWriter",
    "MatrixMd",
    "SourceInfo",
    "RawUsage",
    "Limits",
    "AlternativeRefs",
    "raw_to_matrix",
    "build_event_state_snapshots",
    "event_state_snapshots_to_otv",
    "event_state_asof_to_calendar",
    "event_state_at",
    "sparse_observation_asof_to_calendar",
    "normalize_symbol",
    "check_consistency",
    "ConsistencyReport",
    "rebuild_catalog",
    "rebuild_temp_catalog",
    "BASE_MATRIX_CLASSES",
    "TEMP_MATRIX_CLASS",
    "TEMP_MATRIX_NAME_HINT",
    "MatrixAdmissionError",
    "MatrixGovernanceError",
    "TempMatrixMissing",
    "TempMatrixStale",
    "default_temp_matrix_root",
    "is_temp_matrix_name",
    "parse_temp_matrix_metadata",
    "validate_matrix_admission",
    # ★ 公共消费 API 的模块级便捷函数 (实际方法在 MatrixAdapter 实例上):
    #   adapter = MatrixAdapter()
    #   adapter.load_panel(name, ...)
    #   adapter.load_state_panel(name, ..., calendar=...)
    #   adapter.state_at(name, T)
    #   adapter.load_raw_view(source, dataset, form, spec)
]
