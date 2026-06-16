"""quant_core.data.rqalpha_bridge — 数据 → rqalpha 引擎桥接层.

定位:
- **单向依赖**: 上游 rqalpha (适配目标) + quant_core.data.matrix (数据读取, 走 MatrixAdapter);
  下游被 rqalpha Mod 加载机制延迟引用 (字符串 `lib`), 不被 strategy / factor 反向 import.
- **strategy 与数据源强隔离**: 策略代码 (StrategyBase 子类) 0 数据感知;
  RQAlphaPlusRunner 在 `run()` 时通过 rqalpha config 字符串
  `mod.matrix_data.lib = "quant_core.data.rqalpha_bridge.mod"` 把本模块拉起.
- **约束按需启用**: BacktestConstraints 配置每种约束 (off/matrix/derived);
  用户给数据则约束生效, 不给则降级为乐观无约束.

入口:
- MatrixDataSource: 实现 rqalpha.AbstractDataSource, 读 .data/matrix (通过 MatrixAdapter)
- MatrixDataMod: rqalpha 扩展模块, start_up 时 env.set_data_source(MatrixDataSource(...))
- BacktestConstraints + 各子 Config: 回测约束配置 (price_limit/suspension/st/delist/dividend/split)
- default_field_mapping / default_listed_date_mapping: 默认配置 (可被 mod_config 覆盖)
"""

from quant_core.data.rqalpha_bridge.constraints import (
    BacktestConstraints,
    DelistConfig,
    DividendConfig,
    PriceLimitConfig,
    SplitConfig,
    STConfig,
    SuspensionConfig,
    infer_board_type,
)
from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource
from quant_core.data.rqalpha_bridge.field_mapping import (
    default_field_mapping,
    default_listed_date_mapping,
    obid_to_secucode,
    secucode_to_obid,
    to_obid,
    to_obids,
    to_std_code,
)
from quant_core.data.rqalpha_bridge.cost import (
    SINGLE_SIDE_COST,
    FlatRateCostMod,
    FlatRateStockCostDecider,
)
from quant_core.data.rqalpha_bridge.mod import MatrixDataMod, load_mod

__all__ = [
    "MatrixDataSource",
    "MatrixDataMod",
    "load_mod",
    "SINGLE_SIDE_COST",
    "FlatRateCostMod",
    "FlatRateStockCostDecider",
    "BacktestConstraints",
    "PriceLimitConfig",
    "SuspensionConfig",
    "STConfig",
    "DelistConfig",
    "DividendConfig",
    "SplitConfig",
    "infer_board_type",
    "default_field_mapping",
    "default_listed_date_mapping",
    "secucode_to_obid",
    "obid_to_secucode",
    "to_obid",
    "to_obids",
    "to_std_code",
]
