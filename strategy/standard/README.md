# strategy/standard — 第 2 层 RQAlphaPlus 风格标准化策略

## 用途

成熟标准化策略, 用 RQAlphaPlus init + handle_bar 模式封装. 每个策略一个 `<category>/<name>/v{N}/` 包.

## 包结构 (强制)

```
<category>/<name>/v{N}/
├── strategy.py                   Class (init + handle_bar, 继承 quant_core.strategy.StrategyBase)
├── SPEC.md
├── tags.yaml                     ★ category/horizon/asset/turnover (与 factor 对齐)
├── metrics.json                  sharpe/maxdd/turnover/return
└── MANIFEST.json                 core_version + 引擎 (rqalpha/qlib) + 来源 + 审核
```

## 示例

```python
from quant_core.strategy.strategy_base import StrategyBase

class SectorRotationStrategy(StrategyBase):
    strategy_code = "SECTOR_ROT_V1"
    tags = {"category": "rotation", "horizon": "month", "asset": "sector"}

    def init(self, context): ...
    def handle_bar(self, context, bar_dict): ...
```

## 入库自动写 cache

```
.data/cache/<user>_strategy_<name>/
├── nav.parquet
├── attribution.parquet
├── positions.parquet
└── meta.md
```

## 回测引擎选择 (默认 RQAlphaPlus, 可换 qlib)

```python
from quant_core.strategy.backtest_runner import RQAlphaPlusRunner, QlibRunner
```

## 状态

M0 骨架; M2 演练 5 个.
