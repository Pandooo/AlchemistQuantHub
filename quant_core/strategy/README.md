# quant_core/strategy — 策略契约 + rqalpha 回测集成

> 主入口: **`RQAlphaPlusRunner`** — 用米筐开源 `rqalpha` (5.6.5) 跑真撮合, 数据来自 `.data/matrix/*.parquet` (通过 `quant_core.data.rqalpha_bridge` 桥接).

## 一句话定位

`RQAlphaPlusRunner = class-based 策略代码 + 透传数据合约配置, 调 rqalpha.run_func 逐 bar 跑撮合, 输出 NavFrame + 原生 sys_analyser 结果`.

`HoldingPlanBacktestRunner = 目标持仓事件流 + 执行数据水位 + 日终引擎检查点, 自动选择追加续算 / 回滚重放 / 全量迁移, 始终返回完整历史结果`.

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
| `holding_plan.py` | 业务无关的 `HoldingPlan` / `HoldingEvent` 契约；样本名单必须显式经过 `PositionSizer` 转为目标权重或数量。 |
| `relay.py` | `HoldingPlanBacktestRunner`、续算规划、历史结果原子落盘、回滚与完整序列拼接。 |
| `relay_mod.py` | RQAlpha 原生组合/经纪状态的逐日版本化保存与白名单恢复。 |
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

## 通用目标持仓中继

中继入口不接收因子、域、指数或打分结果，只接收已经确定执行日和仓位含义的
`HoldingPlan`。`execution_date` 是实际下单日；如果上游在 T0 生成信号，必须按 P13
先映射成下一交易日，再把 T+1 收盘执行日写入事件。本层不会猜测信号日，也不会在
没有新事件时重复计算选股。

```python
from quant_core.strategy import (
    BacktestHistory,
    EqualWeightSizer,
    HoldingPlan,
    HoldingPlanBacktestRunner,
)

# 样本名单没有隐含赋权；这里显式选择 95% 总仓位等权。
plan = HoldingPlan.from_memberships(
    {
        "2026-08-03": ["000001.SZ", "600000.SH"],
        "2026-08-10": ["000002.SZ", "600036.SH"],
    },
    sizer=EqualWeightSizer(gross_weight=0.95),
    plan_id="example",
)

# engine="rqalpha" (默认, 逐单撮合) 或 "lightbacktest" (quant_core.lightbacktest 向量化轻量引擎,
# 同一套 state_versions/ 检查点与续算约定; 只执行目标持仓事件流, 不执行 handle_bar 策略)
runner = HoldingPlanBacktestRunner(engine="rqalpha")
first = runner.run(
    holding_plan=plan,
    result_dir="/path/to/result",
    start_date="2020-01-01",
    requested_end="2026-08-10",
    execution_data_watermark="2026-08-08",
    initial_cash=1_000_000,
)
# 实际只会跑到 min(requested_end, execution_data_watermark) = 2026-08-08。

updated = runner.update(
    holding_plan=plan,
    previous_result=BacktestHistory.open("/path/to/result"),
    requested_end="2026-08-17",
    execution_data_watermark="2026-08-17",
    resume_policy="strict",
)
complete_nav = updated.nav.nav        # 完整历史，不是新分段
complete_positions = updated.positions
```

目标事件是“当日执行一次的完整目标快照”，不是每日恒定权重约束。正常成交后持有
实际股数直到下一事件；若订单因停牌等原因被拒绝，未完成标的留在通用 pending
集合中逐交易日重试。期间若出现新事件，旧 pending 会被当前完整目标替换，因此复牌
后执行的是当时有效的最新目标。`targets={}` 是显式清仓；完全没有新事件则维持原持仓。

续算规划有五种结果：

| 动作 | 条件 | 行为 |
|---|---|---|
| `NOOP` | 完整历史已覆盖有效截止日 | 不启动引擎 |
| `RELAY_APPEND` | 旧目标前缀和回测合约未变，且有有效日终检查点 | 从检查点下一交易日继续 |
| `ROLLBACK_REPLAY` | 已覆盖区间内的目标事件发生变化 | 回到首次差异之前的最近检查点再算 |
| `FULL_REPLAY` | 首次运行、合约指纹变化，或旧结果没有检查点 | 从历史起点完整计算；旧格式因此只迁移一次 |
| `BLOCKED` | 有效截止日早于历史起点等不可执行输入 | 不改历史结果并报错 |

有效截止日固定为 `min(requested_end, execution_data_watermark)`。数据水位的业务推演
留在上游；本层只消费最终的执行行情水位。`data_contract_fingerprint` 用于声明历史
数据口径/修订版本：口径未变、仅水位向后增长时保持不变；若历史数据被回修则更换
指纹，runner 会自动全量重放。

检查点逐日保留 RQAlpha 原生 `portfolio` 和 `broker` 字节状态，覆盖现金、份额/净值
基准、持仓数量与成本、前收盘、T+1 队列、冻结资金及未完成订单；同时保存当前目标、
pending 集合和最后事件游标。恢复时明确不载入 `executor`、`sys_analyser` 和旧策略
上下文，避免重复结算、旧统计混入新分段或新持仓计划被覆盖。检查点和完整历史
文件都同时写 SHA-256 旁车校验；最新检查点损坏时回退到更早的有效日终点，历史
净值/持仓文件损坏时则禁止续算。历史目录包含：

```text
result_dir/
├── manifest.json
├── holding_plan.json
├── artifacts/{nav,portfolio,positions,trades}.parquet
├── artifacts/summary.json
└── checkpoints/<contract_fingerprint>/
    ├── state_versions/{portfolio,broker}/<date>.bin
    └── strategy_state/<date>.json
```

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
