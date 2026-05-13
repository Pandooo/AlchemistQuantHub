"""source_adapters — 具体数据源适配器 Protocol。

AQH 模型: 业务消费统一走 MatrixAdapter (matrix-only); 这里仅声明 Protocol, M2 接入实际数据源。

具体数据源适配器 (PklWideTable / Alchemist 等) 实现留 M2 (当前 raw 层未填实数据,
没有需求驱动具体 adapter 实现)。
"""

from quant_core.data.source_adapters.base import DataAdapter

__all__ = ["DataAdapter"]
