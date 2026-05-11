# quant_core/strategy — 策略契约 + rqalpha 回测集成

> 主入口: **`RQAlphaPlusRunner`** — 用米筐开源 `rqalpha` (5.6.5) 跑真撮合, 数据来自 `.data/matrix/*.parquet` (通过 `quant_core.data.rqalpha_bridge` 桥接).

## 一句话定位

`RQAlphaPlusRunner = class-based 策略代码 + 透传数据合约配置, 调 rqalpha.run_func 逐 bar 跑撮合, 输出 NavFrame + 原生 sys_analyser 结果`.

## 关键设计: strategy 与数据源强隔离

- **本模块 0 数据耦合**: `strategy_base.py` / `rqalpha_runner.py` 都不 import 数据层任何模块
- **数据桥接住在 `quant_core/data/rqalpha_bridge/`**: 单向依赖 `data.adapter.MatrixAdapter` + `rqalpha`, 不被 strategy 反向引用
- **运行时加载**: `RQAlphaPlusRunner.run()` 通过 rqalpha config 字符串 `mod.matrix_data.lib = "quant_core.data.rqalpha_bridge.mod"` 让 rqalpha 自己拉起 Mod, strategy 端只是声明数据合约

```
策略代码 (StrategyBase 子类)
   │   0 数据感知
   ▼
RQAlphaPlusRunner.run(strategy, matrix_root=..., stock_fields=..., ...)
   │   把数据合约塞进 rqalpha config dict
   ▼
rqalpha.run_func(config, init=..., handle_bar=...)
   │   按 lib 字符串延迟 import
   ▼
quant_core.data.rqalpha_bridge.mod.MatrixDataMod.start_up(env, mod_config)
   │   构造 MatrixDataSource → env.set_data_source
   ▼
MatrixDataSource → quant_core.data.adapter.MatrixAdapter.get_matrix(...)
   │
   ▼
.data/matrix/*.parquet
```

## 文件清单

| 文件 | 职责 |
|---|---|
| `strategy_base.py` | `StrategyBase` class — 子类覆盖 `init` / `handle_bar` (必) + `before_trading` / `after_trading` / `open_auction` / `handle_tick` (选). **0 import 数据 / 引擎**. |
| `rqalpha_runner.py` | `RQAlphaPlusRunner.run(strategy, ...)` 包装 `rqalpha.run_func`, 通过 mod 字符串注入数据合约, 返回 `BacktestResult`. **0 硬编码 matrix 路径**. |
| `backtest_runner.py` | `BacktestRunner` ABC + re-export. |
| `nav_frame.py` | 净值序列 + 派生指标 (sharpe / maxdd / calmar). |
| `examples/` | `buy_and_hold.py` / `golden_cross.py` (端到端可跑). |
| ~~`weight_frame.py` / `signal_to_weight.py` / `_vectorized_engine.py`~~ | **[DEPRECATED]** 向量化对照路径; rqalpha 走订单流不消费 WeightFrame, M3 删除. |

## 数据桥接 (住在 data 域)

```
quant_core/data/rqalpha_bridge/
├── data_source.py          MatrixDataSource(AbstractDataSource) — 走 MatrixAdapter, 不直读 parquet
├── mod.py                  MatrixDataMod — env.set_data_source(MatrixDataSource(...))
├── field_mapping.py        默认映射加载器 + secucode↔obid (XSHE/XSHG/XBEI) 规则
└── default_mapping.yaml    CS/INDX × {open/high/low/close/volume/total_turnover/prev_close/adj_factor} → matrix unique_name
                            + listed_date 解码合约 (matrix_name + encoding + epoch)
```

调用方传给 `RQAlphaPlusRunner.run()` 的覆盖项 (`stock_fields=`, `index_fields=`, `listed_date_mapping=`, `matrix_root=`) 会透传到 mod_config, 由 Mod 内部解析.

## 最小可跑示例

```python
from rqalpha.apis import order_percent
from quant_core.strategy import StrategyBase

class BuyAndHold(StrategyBase):
    strategy_code = "BUY_AND_HOLD_V1"
    tags = {"category": "active", "horizon": "long", "asset": "stock", "turnover": "low"}

    def init(self, context):
        context.s1 = "000001.XSHE"
        context.fired = False

    def handle_bar(self, context, bar_dict):
        if not context.fired:
            order_percent(context.s1, 1)
            context.fired = True


result = BuyAndHold().run(
    start_date="2023-01-01", end_date="2023-06-30",
    initial_cash=1_000_000, benchmark="000300.XSHG",
    universe=["000001.XSHE", "000300.XSHG"],
)
print(result.summary["total_returns"], result.nav.sharpe)
```

复杂策略走标准 rqalpha API: `from rqalpha.apis import history_bars, order_target_percent, scheduler, get_position, ...`.

## 覆盖默认字段映射 (高级)

切换到别的数据源 (米筐 / Wind / 自定义) 时, 在 run() 显式覆盖:

```python
result = BuyAndHold().run(
    start_date=..., end_date=...,
    stock_fields={                         # 部分键覆盖, 未覆盖键用 default_mapping.yaml
        "close": "rqdata_cn_eq_stock_1d_close",
        "open":  "rqdata_cn_eq_stock_1d_open",
    },
    matrix_root="/custom/path/.data/matrix",
)
```

## 已知缺口 (M2.x)

- [ ] 1m 频率: 接 `.data/matrix/manual_cn_eq_stock_quote_1m_*`
- [ ] 复权 dividend/split 事件流补完整
- [ ] 期货 / 主力合约切换
- [ ] 涨跌停 / 停牌 / ST 字段接入
- [ ] T+1 持仓时序一致性单测 (从原 factor-debug L7 迁入)
