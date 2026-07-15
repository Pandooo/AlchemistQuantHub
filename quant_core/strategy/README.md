# quant_core/strategy — 策略契约 + rqalpha 回测集成

> 主入口: **`RQAlphaPlusRunner`** — 用米筐开源 `rqalpha` (5.6.5) 跑真撮合, 数据来自 `.data/matrix/*.parquet` (通过 `quant_core.data.rqalpha_bridge` 桥接).

## 一句话定位

`RQAlphaPlusRunner = class-based 策略代码 + 透传数据合约配置, 调 rqalpha.run_func 逐 bar 跑撮合, 输出 NavFrame + 原生 sys_analyser 结果`.

`RQAlphaPlusRunner.run(..., callback_exception_types=())` 提供默认关闭的 callback
异常跨引擎边界通道。RQAlpha 5.x 会捕获策略 callback 的普通 `Exception` 并在异常
退出时返回 `None`；调用方只有显式列入某个异常类型时，runner 才包装全部已绑定
callbacks、锁存第一个匹配异常并在 `run_func` 返回后按原类型重抛。空元组不安装
包装器，未列入的业务异常也保持 RQAlpha 原有行为；该参数不能用于把所有
`run_func is None` 全局改成 fail-fast。

## 关键设计: strategy 与数据源强隔离

- **本模块 0 数据耦合**: `strategy_base.py` / `rqalpha_runner.py` 都不 import 数据层任何模块
- **数据桥接住在 `quant_core/data/rqalpha_bridge/`**: 单向依赖 `quant_core.data.matrix.MatrixAdapter` + `rqalpha`, 不被 strategy 反向引用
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
MatrixDataSource → quant_core.data.matrix.MatrixAdapter.get_matrix(...)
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
| `charts.py` | 策略回测标准图表入口, 对齐 `quant_core.factor.charts` 视觉规范, 从 `StrategyResult` 或已落盘策略目录生成 `charts/*.png`. |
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

调用方传给 `RQAlphaPlusRunner.run()` 的覆盖项 (`stock_fields=`, `index_fields=`, `listed_date_mapping=`, `matrix_root=`) 会透传到 mod_config, 由 Mod 内部解析。普通 matrix-store 路径的逐股票完整结构化 bar 使用 DataSource 级有界 LRU，默认 `structured_bar_cache_size=8192`，可覆盖典型单市场全股票工作集；跨市场或更大 universe 可在 `run()` 显式调大，较小内存预算可调小。mmap/PIT 截面路径不使用这份逐股票历史缓存。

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

## 回测约束按需启用 (BacktestConstraints)

**核心原则: 数据驱动, 用户给数据则约束生效, 不给则降级为乐观无约束.**

```python
from quant_core.data.rqalpha_bridge import (
    BacktestConstraints, PriceLimitConfig, SuspensionConfig, ...
)

# 1. 一行起 (推荐): derived 模式 + volume 5% + slippage 2bps
result = strategy.run(
    ...,
    constraints=BacktestConstraints.realistic(),
)

# 2. 全关 (默认): 跟当前 M2 一致
result = strategy.run(...)                  # constraints=None
result = strategy.run(..., constraints=BacktestConstraints.optimistic())

# 3. 部分开: 只开 derived 涨跌停
result = strategy.run(
    ...,
    constraints=BacktestConstraints(
        price_limit=PriceLimitConfig(mode="derived"),
    ),
)

# 4. 严格 matrix 模式: 要求用户提供数据 matrix unique_name
result = strategy.run(
    ...,
    constraints=BacktestConstraints.strict(
        limit_up_field="my_matrix_limit_up",     # date×secucode
        limit_down_field="my_matrix_limit_down",
        suspension_field="my_matrix_is_suspended",
        st_field="my_matrix_is_st",
        delist_field="my_matrix_delist_snapshot",
        dividend_matrix="my_matrix_dividend_events",
        split_matrix="my_matrix_split_events",
        volume_limit_pct=0.05,
        slippage_bps=2.0,
    ),
)
```

| 约束 | 配置 | matrix 模式数据需求 | derived 模式 (无新数据) | rqalpha 集成点 |
|---|---|---|---|---|
| 涨跌停限价 | `PriceLimitConfig` | `limit_up_field` + `limit_down_field` (date×secucode) | `prev_close × board_pcts` 按板别 | `BarObject.limit_up/down` → `_price_reaches_limit` |
| 停牌 | `SuspensionConfig` | `field` (date×secucode bool) | `volume==0/NaN` 推断 | `is_suspended()` + `sys_simulation.inactive_limit` |
| ST | `STConfig` | `field` (date×secucode bool) | — | `is_st_stock()` |
| 退市 | `DelistConfig` | `field` (snapshot, secucode→delist 日) | — | `Instrument.de_listed_date` |
| 现金分红 | `DividendConfig` | `matrix_name` (事件流, 含 ex_dividend_date / cash_before_tax / ...) | — | `get_dividend()` → sys_accounts 入账 |
| 拆股 | `SplitConfig` | `matrix_name` (事件流, 含 ex_date / split_factor) | — | `get_split()` |
| 成交量限制 | `volume_limit_pct: float | None` | rqalpha 原生 (无需新数据) | — | `sys_simulation.volume_limit + volume_percent` |
| 滑点 | `slippage_bps: float` | rqalpha 原生 | — | `sys_simulation.slippage` |

**约束按需启用机制**:
- 每个子 Config 的 `mode='off'` (默认) → 该约束完全关闭, BarObject 返回 NaN, is_suspended/is_st 返回 False, get_dividend/get_split 返回 None
- `mode='matrix'` + 提供 `field/matrix_name` → 从对应 matrix 读真实数据, 约束生效
- `mode='derived'` (仅 price_limit / suspension 支持) → 用现有数据派生 (prev_close × % / volume==0), 无需新落 matrix
- 数据缺失自动降级: matrix 字段读不到 → 该约束实际为 off (不报错), 跟 mode='off' 等价

**对照示例** (跑 `python -m quant_core.strategy.examples.constraints_demo`):

| config | total_ret | sharpe | maxdd | trades |
|---|---|---|---|---|
| optimistic (default) | -15.68% | -1.038 | -24.11% | 88 |
| **realistic** | **-2.17%** | **-0.384** | **-7.47%** | **47** |
| price_limit only (derived) | -15.68% | -1.038 | -24.11% | 88 |
| volume_limit only (5%) | -15.68% | -1.038 | -24.11% | 88 |

(同一周频换仓策略 2023 年, 银行股低波动 → 单独 price_limit / volume_limit 不触发; realistic 中 derived 停牌 + volume 限制联合生效, 显著改变撮合)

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

## 回测图表产物

策略 backtest skill 调用 `quant_core.strategy.charts.render_strategy_backtest_charts()` 生成标准 PNG 图表。`charts/nav.png` 作为历史兼容文件保留, 其样式与 `charts/long_nav.png` 一致。

| 图表 | 含义 | 数据来源 |
|---|---|---|
| `charts/long_nav.png` / `charts/nav.png` | 策略、基准、超额净值 + 回撤组合图 | `BacktestResult.nav` |
| `charts/drawdown.png` | 策略 / 基准 / 超额回撤 | `BacktestResult.nav` |
| `charts/annual_table_actual.png` | 年度策略收益、基准收益、超额收益、最大回撤 | `BacktestResult.nav` |
| `charts/annual_heatmap.png` | 月度收益热力图 | `BacktestResult.nav` |
| `charts/rolling_metrics.png` | 63d/252d 滚动年化收益 + 252d 回撤 | `BacktestResult.nav` |
| `charts/portfolio_exposure.png` | 市值仓位、现金比例、单位净值 | `portfolio.parquet` / `BacktestResult.portfolio` |
| `charts/trade_activity.png` | 月度成交笔数、成交金额、交易成本 | `trades.csv` / `BacktestResult.trades` |
| `charts/position_count.png` | 持仓数量与 HHI 集中度 | `positions.parquet` / `BacktestResult.positions` |
| `charts/summary_snapshot.png` | rqalpha summary 核心指标快照 | `summary.json` / `BacktestResult.summary` |

## 已知缺口 (M2.x)

- [ ] 1m 频率: 接 `.data/matrix/ricequant_cn_eq_stock_quote_1m_*`
- [ ] dividend/split 事件流 matrix 落地 (接口已就绪, 等 data 域接 raw)
- [ ] is_suspended / is_st / delist_date matrix 字段落地 (接口已就绪)
- [ ] 期货 / 主力合约切换
- [ ] T+1 持仓时序一致性单测 (从原 factor-debug L7 迁入)
