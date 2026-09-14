# quant_core/lightbacktest — 轻量向量化回测引擎 (LightBacktest)

> 定位: **RQAlpha 逐单撮合之外的第二条执行路径**。日频 + 收盘执行 + 目标持仓这一最常见场景下,
> 用 numpy 在 (组合 × 标的) 维度一次性撮合记账, 同一份行情面板同时驱动几十个组合。
> 评分侧 (预处理 / 分组 / 信号日程 / 产物列契约) 与 RQAlpha 路径**完全共用**, 差异只在撮合本身。
>
> 消费侧统一用 **`engine="rqalpha" | "lightbacktest"`** 参数路由, 默认仍是 rqalpha (静默更新原则)。

## 一句话

`lightbacktest = 目标持仓事件流 + 原始价格面板 + BacktestConstraints 开关 → 逐日现金/持仓账户 (整手、费率、涨跌停、停牌、成交量、复权连续、退市清算) → 与 RQAlpha 同契约的 NAV/产物`。

## 为什么要有它

| | RQAlpha 路径 | lightbacktest |
|---|---|---|
| 单因子分组回测 (17 组合 × 299 日 × 沪深300) | 8 个子进程 ≈ 12 分钟, 每进程 ~1 GB | **0.17 s** (行情面板首次加载 7 s, 同进程缓存后 0.4 s) |
| 30 因子 × 6 评价域 | ≈ 27 h, 14 核跑满 | ≈ 10 分钟 (瓶颈变成 IC / Barra 等评分侧计算) |
| 分红 / 送转 | 靠 `get_dividend/get_split` 事件流; 因子分组路径此前写死 `optimistic()` (全关) → 除权日跳空记亏 (沪深300 等权 15 个月少算 3.6%) | 默认用后复权因子比值折算进持仓数量 (`corporate_actions="adj_factor"`) |
| 精度 (对照模式, 关掉复权连续/退市清算) | — | 10 组终值差 ≤ 0.35%, 逐日相对差均值 0.03%, G10 日收益相关 0.99998 |

## 文件

| 文件 | 职责 |
|---|---|
| `engine.py` | 核心 `run_lightbacktest(panels, schedules, config)`; `MarketPanels` (原始价格/复权因子/成交量/涨跌停/停牌面板) / `PortfolioSchedule` (目标权重或数量事件流) / `LightBacktestConfig` (执行参数, `from_constraints()` 由 `BacktestConstraints` 派生) / `LightBacktestResult` |
| `panels.py` | `load_market_panels()`: MatrixAdapter / `data_loader` → `MarketPanels`, 按约束开关只加载需要的面板, 进程内小容量缓存 (同一 round 里几十个因子共用一份行情); `DEFAULT_MARKET_FIELDS` 米筐日线字段 |
| `schedule.py` | 因子分组回测共享层: 月末/周末/固定间隔日程 (`month_end_schedule` …), 成员计划 (`build_group_run_plan` → N 组 / 多空腿 / 显式等权基准 / 交错偏移), 产物组装 (`assemble_group_backtest_outputs`, 输出列契约的唯一事实源; `rqalpha_group_backtest` 同样调用它); **符号策略按地区** (`SYMBOL_POLICY_BY_REGION` / `symbol_policy_for_region`, 2026-09-11): `run_score_backtest` 按 close/adj matrix 名推断地区, us 用恒等策略 (gild chain_id 原样), cn/hk 沿用 A 股规则 —— 此前美股列全被 A 股后缀规则判无效, 成员计划为空, 分组净值恒 1.0 而 IC 正常 |
| `factor_groups.py` | `run_factor_group_backtests_light()` — `run_score_backtest(engine="lightbacktest")` 的落点, 与 `rqalpha_group_backtest.run_factor_group_backtests` 同签名同返回 |
| `plan_engine.py` | `LightBacktestPlanEngine.run(strategy_or_plan, **kwargs) -> BacktestResult` — 策略侧: 执行 `HoldingPlan`, 接口对齐 `RQAlphaPlusRunner.run` 子集, 可作为 `HoldingPlanBacktestRunner(engine=...)` 的引擎, 日终检查点按中继约定写 `state_versions/{portfolio,broker}/<date>.bin` |

## 消费侧入口 (参数路由)

| 场景 | 入口 | 选择方式 |
|---|---|---|
| 因子分组回测 | `quant_core.factor.backtest.run_score_backtest` | `FactorScoreBacktestParams(engine="lightbacktest", constraints=..., lightbacktest_options=...)` |
| 因子 SPEC / skill | SPEC.7.2 表 `engine` / `constraints` 行; `run_backtest.py --engine lightbacktest --constraints realistic` (并行子进程自动透传) | 参数解析器 `run_params_from_spec.py` |
| 策略 (目标持仓中继) | `HoldingPlanBacktestRunner(engine="lightbacktest")` | 字符串或引擎实例 |
| 策略 (StrategyRunner) | `StrategyRunner().run(cls, engine="lightbacktest")`; skill `run_backtest.py --engine lightbacktest` | 策略实例 `prepare()` 后需提供 `holding_plan` (HoldingPlan); 纯 `handle_bar` 策略明确报错 |
| 直接调用 | `run_lightbacktest(MarketPanels.from_frames(close, ...), [PortfolioSchedule(...)], LightBacktestConfig(...))` | 任意目标持仓研究 |

## 约束对照表 (与 RQAlpha 语义逐条对齐)

约束统一由 `quant_core.data.rqalpha_bridge.BacktestConstraints` 声明, 两条路径同一份配置;
预设: `optimistic` (全关, 历史默认) / `corporate_actions` (乐观 + 米筐分红/拆股事件流, 只对 RQAlpha 有意义) /
`realistic` (派生涨跌停 + 零量停牌 + 5% 成交量 + 2 bps 滑点 + 分红/拆股) / `strict` / dict。

| 机制 | RQAlpha (桥接) | lightbacktest | 备注 |
|---|---|---|---|
| 执行价 | 当日收盘 (`current_bar`) | 当日收盘 (`price_type="close"`, 可选 `open`) | |
| 下单顺序 | 先卖后买, 卖出回笼现金即时可用 | 同 | `current_bar` 撮合是即时的 |
| 整手 | `_round_order_quantity`: 主板/创业板 100; 科创板 ≥200 后 1 股; 北交所 ≥100 后 1 股 | `lot_rule="cn_board"` 同规则; `fixed` / `none` 可选 | 买入 `floor(可用资金/(价×(1+费率)))`, 卖出向零取整, 清仓可含零股 |
| 费率 | `FlatRateCostMod` 单边 0.0015 | `single_side_cost` 同值 | P13 |
| 涨跌停 | `price_limit`: 买 `≥ limit_up` 拒, 卖 `≤ limit_down` 拒, 容差 1e-7 | 同 (`buy_check`/`sell_check` 可分侧关) | matrix 或 derived (`prev_close × 板别幅度`, 两路径都四舍五入到分); 米筐把新股前 5 日"无涨跌停"编码为 0, 两路径都视为无限价 (2026-09-11 修) |
| 停牌 | `IsTradingValidator` 拒单; `inactive_limit` 零量撤单 | `suspension` / `inactive_limit` 同 | 持仓按最后有效价估值 |
| 成交量 | `round(volume × pct)` 减当日已成交, 整手取整, 市价单余量作废 | 同 (每组合独立, 与 RQAlpha 每次运行独立一致) | |
| 滑点 | `PriceRatioSlippage`: 买加卖减, 夹在涨跌停内; 现金不足**整单拒绝** | 同价, 但买入按滑点后价格**定量**, 不整单拒绝 | 有意差异, 更合理 |
| T+1 | `StockPosition.closable` | 目标持仓调仓同一标的当日只单向交易, 天然满足 | 不建模 |
| 分红 / 送转 | `get_dividend/get_split` 事件流 (需 `dividend/split.mode="matrix"`); 乐观模式下**不入账** | `corporate_actions="adj_factor"`: 后复权因子比值折算持仓数量 (分红视为除权日再投) | RQAlpha 现金分红在到账日入账, 二者差一个时间差 |
| 退市 | 乐观模式下持仓冻结在最后价 | `delist_liquidate=True`: 价格序列终止后按最后有效价清算 (可关) | |
| 现金不足 (权重目标) | 顺序下单先到先得 | `cash_shortfall_policy="sequential"` 同; `prorata` 可选 | |
| 数量目标 | `order_shares(差额)`, 现金不足整单拒 | `target_type="quantity"` 同 | HoldingPlan QUANTITY |
| 追单 | `_HoldingPlanStrategy` 未完成标的次日重试: 权重目标"数量有变化即完成", 数量目标"达到目标股数才完成" | `retry_pending=True` 同两种判定 (计划引擎默认开; 因子分组默认关, 同 `FactorGroupPortfolio`) | 数量目标被成交量截断的部分次日继续 |
| 段起点前的事件 | `_advance_event` 首根 bar 应用最近一个 ≤ 当日的未执行事件 | 同: 段起点前最近一个未执行事件在段首日执行 | 只回测长计划的最近一段不会空仓 |
| 引擎配置 vs 约束 | — | `LightBacktestPlanEngine(engine_config=...)` 只贡献显式改过的执行细节, 约束开关一律以 `constraints` 为准 | 不会出现"声明 realistic 却全关"的静默失效 |
| 检查点 | `state_versions/{portfolio,broker}/<date>.bin` (pickle) | 同布局 (JSON); 合约指纹含引擎身份与实例配置, 换引擎/换配置必然 FULL_REPLAY, 读到对方格式直接报错 | 续算段首日恰为除权日时期初持仓先做复权折算 |
| 目标总值 | `order_target_percent` 逐单重算 `total_value` (费用递减) | 用交易前总值一次算全部目标 | 二阶差异, 见精度数据 |

## 不做的事

盘中 / 分钟 / tick 撮合、限价单、融资融券做空 (多空用两腿合成)、事件驱动策略代码 (`handle_bar`)。
这些仍走 `RQAlphaPlusRunner`。

## 最小示例

```python
import pandas as pd
from quant_core.lightbacktest import MarketPanels, PortfolioSchedule, LightBacktestConfig, run_lightbacktest
from quant_core.data.rqalpha_bridge import BacktestConstraints

panels = MarketPanels.from_frames(close_df, adj_factor=adj_df, volume=vol_df, suspended=susp_df, prev_close=prev_df)
cfg = LightBacktestConfig.from_constraints(BacktestConstraints.resolve("realistic"), initial_cash=1e8)
sched = PortfolioSchedule("top50", [(pd.Timestamp("2025-01-06"), {s: 0.02 for s in members})])
res = run_lightbacktest(panels, [sched], cfg)
res.nav, res.turnover, res.cost, res.rejected_value, res.diagnostics
```

## 验证方式

- `tests/test_lightbacktest.py`: 整手/费率/现金守恒、涨跌停拒单、停牌持有、成交量分批、复权连续、退市清算、
  数量目标、追单、多组合独立性、因子分组契约列、计划引擎检查点续算 (合成数据, 本地临时验证产物不入 git)
- 真实数据对照: 用 r1 已落地的 RQAlpha 产物 (`processed_score.parquet` + `group_nav.parquet`) 直接回放对比
  (`corporate_actions="none", delist_liquidate=False` 对照乐观模式)

## 上游 / 下游

- 上游: `quant_core.data.rqalpha_bridge` (约束声明、费率常量、代码归一)、`quant_core.matrix.MatrixAdapter` (行情面板)、
  `quant_core.factor.backtest` (评分侧 helper)
- 下游: `quant_core.factor.backtest.run_score_backtest` (engine 路由)、`quant_core.factor.rqalpha_group_backtest`
  (共用 `schedule.py`)、`quant_core.strategy.relay.HoldingPlanBacktestRunner` / `StrategyRunner` (engine 路由)、
  `agent/skills/factor/backtest` 与 `agent/skills/strategy/backtest` 的 `--engine` CLI
