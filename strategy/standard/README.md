# strategy/standard — 第 2 层 RQAlphaPlus 风格标准化策略

## 用途

成熟标准化策略, 用 RQAlphaPlus init + handle_bar 模式封装. 每个策略一个 `<category>/<name>/v{N}/` 包.

## 包结构 (强制)

```
<category>/<name>/v{N}/
├── strategy.py                   Class (init + handle_bar, 继承 quant_core.strategy.StrategyBase)
├── SPEC.md
├── tags.yaml                     ★ category/horizon/asset/turnover (strategy 自有标签 schema)
├── metrics.json                  sharpe/maxdd/turnover/return
└── MANIFEST.json                 core_version + 引擎 (rqalpha) + 来源 + 审核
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
{paths.cache.strategy}/{category}/{name}/
├── nav.parquet
├── attribution.parquet
├── positions.parquet
└── meta.md
```

## 回测引擎

唯一引擎 `RQAlphaPlusRunner` (米筐 rqalpha 5.x + .data/matrix 数据源).

```python
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase
```

## 状态

M0 骨架; M2 演练 5 个.
