# SPEC — standard_factor_calmar_composite_long

> **StrategyBase 注册字段**
> - **strategy_code**: `STD_FACTOR_CALMAR_LONG_ALL_V1`
> - **strategy_name**: `标准因子卡玛低相关复合多头`
> - **author**: `panyue`
> - **version**: `0.1.10`
> - **category**: `active`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **market**: `CN_STOCK`
> - **frequency**: `1d`
> - **description**: `基于本地标准因子池卡玛低相关复合 score 的四池月频多头等权策略`
>
> **SPEC 独有字段**
> - **来源类型**: `self_designed`
> - **research_type**: `exploration`
> - **pipeline_method**: `auto-strategy-replicate`
> - **当前状态**: `draft`

## 1. 来源与目标

本策略消费 `factor/panyue/rq_factor_calmar_composite/rounds/r1/results/` 下的四个研究期复合因子 score（v0.1.9 因子池切换为纯标准因子池，移除全部 legacy 研究因子；289 个 active standard factor score 参与筛选，25 个唯一因子被选中）：

| 股票池 | score 文件 | 策略类 | strategy_code |
|---|---|---|---|
| 全 A | `composite_score_local_all.parquet` | `Strategy` | `STD_FACTOR_CALMAR_LONG_ALL_V1` |
| 中证 1000 | `composite_score_local_csi1000.parquet` | `StdFactorCalmarLongCSI1000` | `STD_FACTOR_CALMAR_LONG_CSI1000_V1` |
| 中证 500 | `composite_score_local_csi500.parquet` | `StdFactorCalmarLongCSI500` | `STD_FACTOR_CALMAR_LONG_CSI500_V1` |
| 沪深 300 | `composite_score_local_hs300.parquet` | `StdFactorCalmarLongHS300` | `STD_FACTOR_CALMAR_LONG_HS300_V1` |

每个股票池使用对应指数作为回测基准：全 A 使用万得全 A `881001.WI`，中证 1000 使用 `000852.XSHG`，中证 500 使用 `000905.XSHG`，沪深 300 使用 `000300.XSHG`。图表产物中的 NAV 图必须同时展示策略净值、基准净值和相对/超额净值。

score 的上游逻辑：
- 使用当前本地已落地、active 且未撤回的 standard factor score cache 作为唯一基础因子池（289 个候选）；不再接入 legacy 研究因子。
- IC 方向为 PIT 滚动方向，2010 年开始作为方向滚动起点，2018 年作为回测窗口起点。
- 月频调仓，滚动 12 个月窗口；不同频率因子先 PIT asof 到月末；每个基础因子按方向调整后取前 `min(100, 10%)` 多头组，并用日频 close 历史 NAV 计算窗口内年化收益、最大回撤和 Calmar。
- 按 Calmar 从高到低逐个选择，剔除与已选因子过去 12 个月月底截面方向调整后因子值平均绝对相关 `abs(corr) > 0.6` 的候选，最多选 10 个。
- 最终按窗口内 Calmar 加权得到复合 score。

本策略目标：对四个股票池分别持有复合 score 最高的一组股票，月末信号、下一交易日以 close 口径建仓，组合等权。

## 2. 策略逻辑

### 2.1 信号方向

上游复合 score 已完成基础因子的方向调整和 Calmar 加权，策略层直接按 `score` 降序排序；分值越高，多头优先级越高。

### 2.2 调仓日

- 信号日为 score 文件的 index，即各月月末截面日期。
- 实盘可交易日为信号日之后的下一个交易日，使用股票 close 矩阵交易日历对齐。
- 若某个信号日之后没有可用交易日，则跳过。

### 2.3 持仓构建

- 每个股票池单独运行一个策略类。
- 每次调仓取当期非空 score 降序前 `min(max_holdings=100, top_pct=10%)`，至少 1 只。
- 下单标的必须在当前 bar 有有效 close 价格；价格为 NaN 或不大于 0 时跳过当次下单。
- 组合多头等权，目标权重为 `1 / N`。
- 调仓时先卖出不在目标列表的持仓，再对目标列表逐只下达 `order_target_percent`。
- 不做行业、市值、风格或指数成分权重约束。

## 3. 参数词汇表

| 参数 | 值 | 含义 | 备注 |
|---|---:|---|---|
| `source` | `local_standard_factor_cache` | 基础因子池来源 | 当前已落地、active、未撤回 standard factor score cache（289 个候选） |
| `pool_set` | `all,csi1000,csi500,hs300` | 股票池 | 四个策略类分别回测 |
| `rebalance_frequency` | `M` | 月频 | 信号来自月末 score |
| `execution_lag` | `1 trading day` | 建仓滞后 | 月末信号后下一交易日下单 |
| `execution_price` | `close` | 撮合价格口径 | SPEC.7 使用 `matching_type=current_bar` |
| `top_pct` | `0.10` | 多头组比例 | 对应十组中的第一组 |
| `max_holdings` | `100` | 单池最大持仓数 | 多头取前 `min(100, 10%)` |
| `min_holdings` | `1` | 最少持仓数 | 避免极端小池为空 |
| `weighting` | `equal_weight` | 权重方式 | 多头等权 |
| `factor_corr_threshold` | `0.6` | 因子筛选相关性阈值 | 上游已执行 `abs(corr) > 0.6` 剔除 |
| `rolling_window_months` | `12` | 上游 Calmar/相关性窗口 | 上游复合 score 已固化 |
| `benchmark_all` | `881001.WI` | 全 A 基准 | 万得全 A |
| `benchmark_csi1000` | `000852.XSHG` | 中证 1000 基准 | 中证 1000 |
| `benchmark_csi500` | `000905.XSHG` | 中证 500 基准 | 中证 500 |
| `benchmark_hs300` | `000300.XSHG` | 沪深 300 基准 | 沪深 300 |

## 4. 信号定义与调仓流程

1. 在 `prepare()` 读取对应股票池的复合 score，并把月末信号日映射到下一交易日。
2. `handle_bar(T)` 若 `T` 不是已映射的调仓交易日，则不操作。
3. 取 `signal[T]` 非空股票，按 score 降序取前 `min(max_holdings, ceil(non_null_count * top_pct))`。
4. 使用 `StrategyBase.filter_tradable()` 将证券代码规范化到 rqalpha order_book_id，并过滤当下不可交易标的；随后用当前 bar 的 close 价格过滤 NaN 或不大于 0 的标的。
5. 对不在目标列表的当前持仓执行 `order_target_percent(obid, 0.0)`。
6. 对目标列表执行等权 `order_target_percent(obid, 1 / len(targets))`。
7. rqalpha bridge 辅助字段 `ricequant_cn_eq_stock_quote_1d_prev_close`、`ricequant_cn_eq_stock_quote_1d_adj_factor`、`ricequant_cn_cs_basicinfo_listed_date` 不参与信号排序，仅用于引擎字段合约与证券生命周期识别。

## 5. 数据合约

### 5.1 研究期信号输入

| 用途 | 文件 | 可见性约束 | 消费位置 |
|---|---|---|---|
| all pool score | `factor/panyue/rq_factor_calmar_composite/rounds/r1/results/composite_score_local_all.parquet` | 月末截面，信号日后下一交易日交易 | `prepare()` |
| csi1000 pool score | `factor/panyue/rq_factor_calmar_composite/rounds/r1/results/composite_score_local_csi1000.parquet` | 同上 | `prepare()` |
| csi500 pool score | `factor/panyue/rq_factor_calmar_composite/rounds/r1/results/composite_score_local_csi500.parquet` | 同上 | `prepare()` |
| hs300 pool score | `factor/panyue/rq_factor_calmar_composite/rounds/r1/results/composite_score_local_hs300.parquet` | 同上 | `prepare()` |

说明：这是 research 阶段临时依赖。standard 入库前应把复合 score 迁移为 standard factor/cache 后再消费。

### 5.2 rqalpha 股票字段映射

| 用途 | rqalpha field | matrix unique_name | 状态 |
|---|---|---|---|
| stock bar | `open` | `ricequant_cn_eq_stock_quote_1d_open` | 已读 matrix md；用于 rqalpha 日线 bar 与估值 |
| stock bar | `high` | `ricequant_cn_eq_stock_quote_1d_high` | 已读 matrix md；用于 rqalpha 日线 bar 与估值 |
| stock bar | `low` | `ricequant_cn_eq_stock_quote_1d_low` | 已读 matrix md；用于 rqalpha 日线 bar 与估值 |
| stock bar | `close` | `ricequant_cn_eq_stock_quote_1d_close` | 已读 matrix md；用于 rqalpha 日线 bar 与估值 |
| stock bar | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | 已读 matrix md |
| stock bar | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | 已读 matrix md |
| stock bar | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` | 已读 matrix md |
| stock bar | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | 已读 matrix md；策略不直接做复权计算 |

### 5.3 上市日映射

rqalpha bridge 使用 `ricequant_cn_cs_basicinfo_listed_date`，编码为 `iso` 字符串日期。

### 5.4 股票池

不在 SPEC.5 固定 universe 列表；每个策略类在 `prepare()` 根据对应 score 文件列名设置 `_universe_obids`，由 `StrategyRunner` 透传给 matrix data source，以减少回测加载范围。

### 5.5 基准指数 close 矩阵

| 股票池 | benchmark | matrix unique_name | 列名 | 状态 |
|---|---|---|---|---|
| 全 A | 万得全 A | `wind_cn_eq_index_wanda_1d_s_dq_close` | `881001.WI` | 已读 matrix md；覆盖 1990-12-19 ~ 2026-06-02 |
| 中证 1000 | 中证 1000 | `ricequant_cn_eq_index_quote_1d_close` | `000852.XSHG` | 已读 matrix md；覆盖 2005-01-03 ~ 2026-05-29 |
| 中证 500 | 中证 500 | `ricequant_cn_eq_index_quote_1d_close` | `000905.XSHG` | 已读 matrix md；覆盖 2005-01-03 ~ 2026-05-29 |
| 沪深 300 | 沪深 300 | `ricequant_cn_eq_index_quote_1d_close` | `000300.XSHG` | 已读 matrix md；覆盖 2005-01-03 ~ 2026-05-29 |

基准净值按回测 NAV 日期对齐 close 序列并归一到 1.0；相对净值定义为 `strategy_nav / benchmark_nav` 后再归一到 1.0。

> 2026-07-02 数据源治理 (v0.1.10): 全 A 基准 matrix 由 `wind_cn_eq_index_wanda_1d_close` 更换为 `wind_cn_eq_index_wanda_1d_s_dq_close` — 二者为同一 raw 字段的重复 matrix (数值逐字节相同), 前者已退役。数据等价, 不影响回测结果。

## 6. 回测约束

### 6.1 PriceLimitConfig

- mode: `off`
- buy_check: `true`
- sell_check: `true`

### 6.2 SuspensionConfig / volume / slippage

- suspension.mode: `off`
- volume_limit_pct: `None`
- slippage_bps: `5.0`

### 6.3 STConfig / DelistConfig

- st.mode: `off`
- delist.mode: `off`

### 6.4 DividendConfig / SplitConfig

- dividend.mode: `off`
- split.mode: `off`
- commission_multiplier = `3.3333`
- tax_multiplier = `1.0`

```python
extra_mods = {
    "matrix_data": {
        "listed_date_mapping": {
            "matrix_name": "ricequant_cn_cs_basicinfo_listed_date",
            "encoding": "iso",
        }
    }
}
```

成本口径：rqalpha 股票默认佣金 `commission_multiplier=1.0` 近似万三佣金 + 千一印花税；本策略使用 `commission_multiplier=3.3333` 约等于单边千一佣金，`tax_multiplier=1.0` 保持卖出千一印花税，叠加 `slippage_bps=5.0`。买入约千一点五，卖出约千二点五，往返平均单边约千二，贴近“交易成本 + 滑点 + 印花税千2”的口径。

## 7. rqalpha 集成

- frequency = `1d`
- matching_type = `current_bar`
- stock_t1 = `true`
- handle_bar 频率: `1d` 每个交易日 bar 触发；只有映射到信号日下一交易日的 bar 执行调仓。
- 下单 API 选择: `order_target_percent`，卖出非目标持仓到 0，再把目标持仓设为等权。
- run() 参数清单: `start_date=2018-02-01`, `end_date=2026-05-29`, `initial_cash=100000000`, `frequency=1d`, `matching_type=current_bar`。
- commission_multiplier = `3.3333`
- tax_multiplier = `1.0`
- slippage_model = `"PriceRatioSlippage"`

说明：rqalpha 1d `matching_type=current_bar` 使用当前 bar close 撮合；信号在上一月末生成并映射到下一交易日，因此满足 T+1 close 建仓。

## 8. 策略集声明

| class | strategy_code | pool | score file |
|---|---|---|---|
| `Strategy` | `STD_FACTOR_CALMAR_LONG_ALL_V1` | all | `composite_score_local_all.parquet` |
| `StdFactorCalmarLongCSI1000` | `STD_FACTOR_CALMAR_LONG_CSI1000_V1` | csi1000 | `composite_score_local_csi1000.parquet` |
| `StdFactorCalmarLongCSI500` | `STD_FACTOR_CALMAR_LONG_CSI500_V1` | csi500 | `composite_score_local_csi500.parquet` |
| `StdFactorCalmarLongHS300` | `STD_FACTOR_CALMAR_LONG_HS300_V1` | hs300 | `composite_score_local_hs300.parquet` |

| class | benchmark_code | benchmark_field |
|---|---|---|
| `Strategy` | `881001.WI` | `wind_cn_eq_index_wanda_1d_s_dq_close` |
| `StdFactorCalmarLongCSI1000` | `000852.XSHG` | `ricequant_cn_eq_index_quote_1d_close` |
| `StdFactorCalmarLongCSI500` | `000905.XSHG` | `ricequant_cn_eq_index_quote_1d_close` |
| `StdFactorCalmarLongHS300` | `000300.XSHG` | `ricequant_cn_eq_index_quote_1d_close` |

## 9. 回测区间与预期

- 起止时间: 2018-02-01 ~ 2026-05-29
- initial_cash: 100000000

| 参数 | 值 |
|---|---|
| `start_date` | `2018-02-01` |
| `end_date` | `2026-05-29` |
| `initial_cash` | `100000000` |
| `frequency` | `1d` |
| `report_benchmark_set` | pool-specific: all=`881001.WI`; csi1000=`000852.XSHG`; csi500=`000905.XSHG`; hs300=`000300.XSHG` |

说明：上述对照指数仅用于 `benchmark_nav.csv`、统计表和图表；rqalpha 内置 benchmark 模块不启用，避免不同来源指数 close matrix 的字段映射差异影响订单回测。

预期产物：
- 四个策略类分别输出 `nav.csv`、`benchmark_nav.csv`、`portfolio.parquet`、`trades.csv`、`positions.parquet`、`summary.json`、`statistic_all.csv`、`statistic_by_year.csv`、`BACKTEST_REPORT.md`。
- `charts/long_nav.png` 与 `charts/nav.png` 展示策略净值、基准净值和相对/超额净值；`charts/drawdown.png` 展示策略、基准、超额回撤。
- 汇总输出位于 `rounds/rN/strategies/_summary.csv` 与 `rounds/rN/BACKTEST_REPORT.md`。

## 10. 前视偏差与边界清单

- [x] 因子方向使用未来信息：上游方向计算为 PIT 滚动；2010 起滚动，2018 起回测。
- [x] Calmar/相关性使用未来信息：上游 rolling 12m 仅使用调仓日前历史窗口。
- [x] 月末信号当天成交：策略将信号日映射到下一交易日，T+1 建仓。
- [x] 调仓时点与持仓时序：`handle_bar` 仅在下一交易日执行，避免信号日即时成交。
- [x] 未来收益对齐：策略层只消费上游已固化 score，不读取未来收益或未来净值。
- [x] 研究期 score 直读 parquet：仅 research 阶段允许；standard 入库前迁移到 standard factor/cache。
- [x] rqalpha 默认 GILD 字段回落：SPEC.5 覆盖完整股票字段；SPEC.6 覆盖 listed_date_mapping。
- [x] 沪深北代码混用：`filter_tradable()` 与 rqalpha bridge 统一转换到 order_book_id。
