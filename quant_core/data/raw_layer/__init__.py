"""quant_core.data.raw_layer — raw 层抽象。

- RawSpec: 单数据集的 raw 层 schema (source/table/cache_dir/date_col/asset_col/unique_key/exchange)
- RawLoader Protocol: load_partition / available_partitions / schema, 各 source 实现
- RawCatalog: 扫描 data/registry.yaml + .data/raw/ 提供 list/get/by_field/suggest 检索
- ParquetPartitionLoader: 通用 parquet 分片加载器 (M1 内置实现, 90% 场景够用)
"""

from quant_core.data.raw_layer.catalog import RawCatalog
from quant_core.data.raw_layer.loader import (
    ParquetPartitionLoader,
    RawLoader,
    RawLoadError,
)
from quant_core.data.raw_layer.spec import RawSpec

__all__ = [
    "RawSpec",
    "RawLoader",
    "RawLoadError",
    "ParquetPartitionLoader",
    "RawCatalog",
]
