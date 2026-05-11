"""quant_core.data.rqalpha_bridge — 数据 → rqalpha 引擎桥接层.

定位:
- **单向依赖**: 上游 rqalpha (适配目标) + quant_core.data.adapter / field_registry (数据读取);
  下游被 rqalpha Mod 加载机制延迟引用 (字符串 `lib`), 不被 strategy / factor 反向 import.
- **strategy 与数据源强隔离**: 策略代码 (StrategyBase 子类) 0 数据感知;
  RQAlphaPlusRunner 在 `run()` 时通过 rqalpha config 字符串 `mod.matrix_data.lib =
  "quant_core.data.rqalpha_bridge.mod"` 把本模块拉起.

入口:
- MatrixDataSource: 实现 rqalpha.AbstractDataSource, 读 .data/matrix (通过 MatrixAdapter)
- MatrixDataMod: rqalpha 扩展模块, start_up 时 env.set_data_source(MatrixDataSource(...))
- default_field_mapping / default_listed_date_mapping: 默认配置 (可被 mod_config 覆盖)
"""

from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource
from quant_core.data.rqalpha_bridge.mod import MatrixDataMod, load_mod
from quant_core.data.rqalpha_bridge.field_mapping import (
    default_field_mapping,
    default_listed_date_mapping,
    secucode_to_obid,
    obid_to_secucode,
)

__all__ = [
    "MatrixDataSource",
    "MatrixDataMod",
    "load_mod",
    "default_field_mapping",
    "default_listed_date_mapping",
    "secucode_to_obid",
    "obid_to_secucode",
]
