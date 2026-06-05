"""quant_core.data.adapter — 数据 adapter 集中。

- raw_to_matrix: 5 形态 (OV/OTV/OOTV/OTTV/OTIV) raw → matrix 转换
- matrix_updater: raw 更新触发 matrix 同步 (含增量)
- catalog_builder: 扫描 .data/matrix/ 重建 CATALOG.md
- matrix_catalog: matrix 反向检索 (by_field / suggest / search_md / alternatives)
- time_consistency: raw vs matrix 时间一致性
- matrix_query: MatrixAdapter (按需查询接口)
- event_state: 稀疏事件区间 → 完整事件日状态快照 + row-level as-of
- md_generator: matrix .md 4 节自动派生
- cache_writer: cache 子目录式落地
- form_handlers/: 5 形态 handler
"""

from quant_core.data.adapter.cache_writer import CacheWriter
from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog, rebuild_temp as rebuild_temp_catalog
from quant_core.data.adapter.matrix_catalog import MatrixCatalog, TempMatrixCatalog
from quant_core.data.adapter.matrix_governance import (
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
from quant_core.data.adapter.matrix_query import MatrixAdapter
from quant_core.data.adapter.matrix_updater import MatrixUpdater
from quant_core.data.adapter.md_generator import (
    AlternativeRefs,
    Limits,
    MatrixMd,
    RawUsage,
    SourceInfo,
)
from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_asof_to_calendar,
    event_state_at,
    event_state_snapshots_to_otv,
    sparse_observation_asof_to_calendar,
)
from quant_core.data.adapter.raw_to_matrix import convert as raw_to_matrix
from quant_core.data.adapter.symbol_normalize import normalize_symbol
from quant_core.data.adapter.time_consistency import ConsistencyReport, check as check_consistency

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
