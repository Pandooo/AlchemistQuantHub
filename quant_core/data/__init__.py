"""quant_core.data — 数据契约 + 集中 adapter

- adapter/: raw → matrix 转换 + 5 形态处理 + 时间一致性 + 查询接口
- field_registry: DataFieldSpec (字段语义)
- universe: Universe (股票池, ST/上市/停牌/动态成分股)
- materialization: 热数据 pkl 缓存 (来自 CQ)
- source_adapters: pkl/cache_parquet/financial_long 等具体源适配器
"""

from quant_core.data.field_registry import DataFieldSpec
from quant_core.data.universe import Universe

__all__ = ["DataFieldSpec", "Universe"]
