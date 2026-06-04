"""quant_core.data — 数据契约 + matrix 标准入口

- matrix/: MatrixAdapter / MatrixBuilder / MatrixUpdater / MatrixAuditor / delete_matrix + CLI
- adapter/: raw → matrix 底层转换 + 5 形态处理 + 时间一致性 + PIT 重采样
- universe: Universe (股票池, ST/上市/停牌/动态成分股)
- materialization: 热数据 parquet 缓存

注: field_registry 已于 2026-05-12 弃用 (62 个 1:1 映射全冗余).
Dependency.field 直接传 matrix 全名, 不再走短名→matrix 映射.
"""

from quant_core.data.universe import (
    Universe,
    UniverseMembershipNotAvailable,
    index_membership_matrix_name,
    normalize_index_order_book_id,
)
from quant_core.data.matrix import (
    MatrixAdapter,
    MatrixAuditor,
    MatrixBuilder,
    MatrixUpdater,
    delete_matrix,
)

__all__ = [
    "MatrixAdapter",
    "MatrixAuditor",
    "MatrixBuilder",
    "MatrixUpdater",
    "delete_matrix",
    "Universe",
    "UniverseMembershipNotAvailable",
    "index_membership_matrix_name",
    "normalize_index_order_book_id",
]
