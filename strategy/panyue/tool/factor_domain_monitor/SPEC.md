# SPEC — factor_domain_monitor

> **用途**: 人与助理在动代码之前对齐逻辑的“合约文件”。
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `FACTOR_DOMAIN_MONITOR_V1`
> - **strategy_name**: `因子多域多头监控框架`
> - **author**: `panyue`
> - **version**: `0.7.0`
> - **category**: `tool`
> - **horizon**: `W/M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `监控传统因子与当前AI因子在多个宽基域内的周月频多头净值和全套技术指标`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `tool_framework`
> - **来源报告**: —
> - **文献ID**: —
> - **策略族**: `factor_dynamic_research`
> - **研究类型 (research_type)**: `monitor_research`
> - **pipeline_method**: `auto-strategy-replicate / multi_domain_registry_research`
> - **当前状态**: `holding_market_metrics_complete`（r5 已完成六项持仓市场指标、456 套指标动量研究及 Web 消费对齐）

## 1. 来源

本项目为自研工具框架，无原始研报。用户于 2026-08-24 要求扩大既有 AI 因子多域监控的因子范围，新建独立的“因子多域多头监控框架”，同时覆盖传统因子和当前合法 AI 因子。

用户确认的因子范围为：

1. `.data/factor/result` 下所有非 `other` 分类目录中的 standard 因子结果；
2. `other` 分类中 `current_internal_ai_v3` 的 28 个 A 股股票轴 AI 因子；
3. `other` 分类中的其余 `REMOTE_*`、retired AI、行业轴 AI 及其他结果全部排除。

2026-08-24 在阿里云 `/lakebase/data/factor/result` 与统一状态库的盘点结果：非 `other` 因子 281 个，current AI 股票因子 28 个，合计 309 个。此前用户口述的“236 个、计算到 6 月 31 日”不再作为筛选条件：6 月没有 31 日，且传统因子的最后非空截面因日频、财报与事件更新节奏不同而分散。池资格只由本节确认范围及冻结快照决定。

2026-08-25 等价性门控发现云端只有 GILD 未复权收盘价，缺少 GILD 开高低、成交量/额、前收和复权因子；旧逐账户路径因此没有实际执行 5% 成交量容量约束。用户随即确认不补建、不对齐 GILD，股票基础行情和其他交易数据全部改用已有且完整的 RiceQuant matrix。旧 r2 仅作问题诊断，不是正式结果；逐账户基准和向量引擎必须共同使用本版全 RiceQuant 股票数据口径重新计算。

2026-08-25 用户要求按照 AI 专项 `ai_factor_domain_monitor` 的“动量研究”页面与计算口径，为当前 309 因子范围等价构建独立动量研究。该研究复用本项目 r5 已冻结的 selected-long sleeve、指标立方体和动态水位，不回读 AI 专项产物，也不改变任何股票层回测参数。

2026-08-26 用户进一步要求只调整本专项的指标择时分档：由四组改为十组，每 10% 的因子自身历史分位为一组，依次标记为 0～9。AI 专项原有四档产物不随本次修改重算；共享 Web 组件必须根据各专项 manifest 的 `signal_labels` 动态展示，不能把 AI 四档写死为十档。

2026-08-26 用户要求把动量研究详情中的“历史单调性稳定度”图替换为“指标 IC”图，并随即明确指标 IC 必须日频计算：周频研究的未来收益周期为 5 个交易日，月频研究为 20 个交易日。每个交易日 T 以因子为截面，计算连续指标原值与各因子 T+1 收盘起、向后持有 5/20 个交易日的 sleeve 净超额收益之间的 Spearman 系数；图中左轴展示逐日 IC 算术累加并保留普通数值格式，右轴展示原始日频 IC 的向后 5 个有效交易日简单移动平均及全区间原始 IC 均值横线并按百分数显示，平均原始 IC 数值直接写入图例。十档净值、历史单调性产物和分类表字段继续保留，只有详情时序图改用指标 IC。

2026-08-26 用户进一步确认指标 IC 应检验与择时信号一致的“因子自身过去一年历史分位”，而不是未经转换的指标原值。每个因子先在 `[T-1个日历年,T]` 的自身有效指标序列内计算平均秩分位，再于 T 日跨因子计算该历史分位与未来收益的 Spearman；不再做额外横截面 z-score，因为 Spearman 只使用截面排序，任何单调标准化都不会改变 IC。新增累计 IC 胜率历史序列，定义为截至 T 的有效原始日频 IC 中严格大于 0 的比例，IC=0 计为未胜；Web 放在左二轴并按百分数展示。

2026-08-26 用户要求参考 standard 因子库中的 volatility、reversal、momentum、liquidity 公式族，为因子多头增加股票市场状态指标。新增指标使用选中多头侧在 T 日已经生效的最新目标权重：新有效目标在 execution date 起覆盖旧目标；本周期没有形成新目标时保留上一目标。这里的“持仓”明确指 `sleeve_holdings.parquet` 冻结的目标组合，不伪装成受停牌、涨跌停、容量和整数手约束后的逐笔实际成交持仓；股票层回测净值仍保留全部真实交易限制。股票指标缺值时只在当日有效股票上重归一目标权重，不设覆盖率比例硬门。

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —
- **数据妥协事件**: 无。因子有不同起止水位时按各账户动态起止，不缩短参数、不前填分值、不要求全池共同水位。

本项目继承 `tool/ai_factor_domain_monitor` 已由用户确认的固定回测口径，只扩大因子池并建立独立产物与 Web 页面，不覆盖原 AI 专项项目及其历史 rounds。

指标动量研究是对既有 309 因子 sleeve 的诊断性分档检验，不向股票层重复下单、不生成最终 allocator。它继续使用全样本选中多头方向，因此只能研究指标状态与下一期 sleeve 表现的关系，不能直接解释为历史可交易择时策略。

## 2. 策略逻辑

### 2.1 研究目标

把每个因子在每个宽基域中实现为周频和月频两套可执行的极端分组账户，观察其多头净值、域指数超额和多维技术状态。框架用于比较和监控，不把不同因子合并成一个股票组合，也不在本阶段定义因子配置权重。

### 2.2 可能有效的原因

- 不同传统因子与 AI 因子对应不同的信息扩散、风险补偿和交易行为，收益具有域依赖与时变性。
- 在域内重新标准化并与官方域指数比较，可减少市值、市场方向和全市场分布变化对因子状态的污染。
- 周频与月频双账户、多个滚动周期和多类指标可把短期变化、中期趋势、回撤修复、因子拥挤度分别观察。

### 2.3 可能失效的原因

- 大量传统因子来自同一财务字段的相近变换，因子数增加不等于独立信息增加。
- AI 因子与传统因子可能共享输入或预测目标，因子间相关性高时会形成重复暴露。
- 因子池和最终多头方向均使用当前可见的完整历史，存在存活者偏差和方向选择偏差。
- 稀疏或较晚开始的因子样本较短，指标稳定性与长历史因子不可直接等同解释。

### 2.4 与 AI 专项框架的关系

| 项目 | 因子池 | 用途 | 是否覆盖旧产物 |
|---|---:|---|---|
| `ai_factor_domain_monitor` | 28 个 current AI | AI 专项监控与既有指标动量研究 | 否 |
| `factor_domain_monitor` | 281 个非 other + 28 个 current AI | 传统+AI 全因子监控 | 新项目，独立 rounds 与 Web 菜单 |

## 3. 参数词汇表

### 3.1 注册架构

| 参数 | 单位 | 含义 | v1 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `factor_pool_registry` | 方法 | 因子池注册入口 | `all_factor_current_v1` | 通过 StateIndex 和标准结果存在性解析，round 内冻结 | 用户确认 |
| `domain_registry` | 方法 | 域注册入口 | `broad_v1` | 支持 matrix 与 union resolver | 沿用同族已确认值 |
| `parameter_registry` | 方法 | 分组、资格、调仓、成本参数入口 | `periodic_extreme_group_v3` | 参数集唯一且不可由调用方散落覆盖 | 沿用同族已确认值 |
| `metric_registry` | 方法 | 指标注册入口 | `multi_horizon_v4` | 每项声明输入、方向、窗口、最小样本与作用域 | 用户要求丰富多头市场指标 |
| `allocator_registry` | 方法 | 动态配置入口 | 空 | 本项目禁止自动配置因子 | 工具边界 |

固定维度：T+1 收盘成交、单边综合费率、股票等权、Top/Bottom 两个 long-only 候选、方向选择规则、域指数基准、周/月双频、指标公式。可变维度：因子池快照、域集合、参数集、指标集。新增或删除因子必须注册新池 ID 或新 round，不改写历史快照。

### 3.2 因子池

| 参数 | 值 | 说明 |
|---|---|---|
| `non_other_pool_rule` | `factor_standard lifecycle=registered AND category != other AND score.parquet exists` | 冻结时同时验证 StateIndex 与结果文件 |
| `non_other_count` | 281 | profit 145、growth 46、value 26、momentum 18、reversal 16、volatility 11、liquidity 9、size 7、sentiment 3 |
| `non_other_code_sha256` | `a3fb154ed0ab237b2f7994318c06e93110fb32290e24029965f54aee7141bb6e` | 排序代码逐行拼接后的 SHA-256 |
| `current_ai_pool_id` | `current_internal_ai_v3` | 29 个合法 AI 中剔除 1 个中信一级行业轴 |
| `current_ai_count` | 28 | 仅 A 股股票轴 |
| `current_ai_code_sha256` | `c5adb62971b7c4685b6a25e33ad872feed89ba999c2af55ef738f60f50bbc733` | 排序代码逐行拼接后的 SHA-256 |
| `combined_count` | 309 | 两个子池代码无交集 |
| `combined_code_sha256` | `f0bcfdec565568fc1db17265e5929bfd3726fa42c7fab481bcf208dbdde2b14b` | r1 注册快照锚点 |
| `factor_axis` | `CN_STOCK` | 与域成员无交集的非股票列自动丢弃；不得把行业轴作为股票下单 |

28 个 current AI 因子沿用已冻结清单：

- `INTERNAL_AI_DEEP_GRU`
- `INTERNAL_AI_AGRU_DAILYQUOTE_PUBLIC`
- `INTERNAL_AI_RNNFUND_PUBLIC`
- `INTERNAL_AI_RNNFUND_T20_PUBLIC`
- `INTERNAL_AI_RNNFUND_MOMENTUM`
- `INTERNAL_AI_RNNFUND_BETA_PUBLIC`
- `INTERNAL_AI_RNNCOMBHS300SZ50_PUBLIC`
- `INTERNAL_AI_RNNCOMBZZ500ZZ1000_PUBLIC`
- `INTERNAL_AI_RNNCOMBBETA`
- `INTERNAL_AI_TRA_PUBLIC`
- `INTERNAL_AI_FTRANS9_PUBLIC`
- `INTERNAL_AI_FACTORVAE_PUBLIC`
- `INTERNAL_AI_FACTORVAE_NEW_PUBLIC`
- `INTERNAL_AI_HIST_PUBLIC`
- `INTERNAL_AI_FACTORGCL_PUBLIC`
- `INTERNAL_AI_FIMAGE_PUBLIC`
- `INTERNAL_AI_DL_1_PUBLIC`
- `INTERNAL_AI_SCORES_V0_PUBLIC`
- `INTERNAL_AI_SCORES_V2_PUBLIC`
- `INTERNAL_AI_SCORES_V3_PUBLIC`
- `INTERNAL_AI_SCORES_V4_PUBLIC`
- `INTERNAL_AI_SCORES_V4_STYLE_PUBLIC`
- `INTERNAL_AI_SCORES_V0_HY_PUBLIC`
- `INTERNAL_AI_SCORES_V2_HY_PUBLIC`
- `INTERNAL_AI_SCORES_V3_HY_PUBLIC`
- `INTERNAL_AI_SCORES_V4_HY_PUBLIC`
- `INTERNAL_AI_SCORES_V4_STYLE_HY_PUBLIC`
- `INTERNAL_AI_SCORES_V3_HQB`

### 3.3 域、分组与资格

| 参数 | 值 | 说明 |
|---|---|---|
| `domain_set` | `csi300,csi500,csi1000,csi800,csi1800` | 使用信号日 PIT 成分 |
| `group_policy` | N<100→5；100≤N≤1000→10；N>1000→20 | N 为过滤 ST、停牌后的域股票数，不随因子缺值改变 |
| `candidate_count` | `K=ceil(N/G)` | Top 最高 K，Bottom 最低 K，并列按证券代码稳定打破 |
| `candidate_sides` | `top,bottom` | 两侧都是非负权重、可买入的 long-only 账户，不做空 |
| `stock_weighting` | 等权 | 每侧有效目标股票等权 |
| `coverage_policy` | 只诊断 | 不设覆盖率比例硬门 |
| `min_valid_score_policy` | `valid_score_count >= 2K` | 确保 Top/Bottom 不重叠 |
| `score_standardization` | 域内总体标准化 | eligible 截面减均值后除以总体标准差，再排序并计算 IC |
| `long_direction_selection` | 全样本扣费后期末净值较高侧 | 相等时选 Top；仅供研究展示 |

### 3.4 调仓、成本与时间水位

| 参数 | 值 | 说明 |
|---|---|---|
| `rebalance_frequencies` | `weekly,monthly` | 周末/月末最后交易日生成信号 |
| `execution_lag` | 1 个交易日 | 信号 T 或顺延信号 D 的下一交易日收盘成交 |
| `single_side_cost` | 0.0015 | 买卖对称、含印花税、纯比例 |
| `slippage_bps` | 5.0 | 单边滑点 |
| `volume_limit_pct` | 0.05 | 当日同一账户、同一证券的唯一申报不超过当日成交量 5% |
| `order_style` | 市价申报 | `order_shares` 默认市价单，使用当日 close 撮合 |
| `market_order_max_shares` | 50000 股/证券/日 | 科创板及其他 A 股市价申报单笔上限；沿用现有回测每只证券每日只申报一次的频率 |
| `main_board_buy_lot` | 100 股 | 非科创板 A 股买入数量必须为 100 股整数倍 |
| `star_board_buy_lot` | 最低 200 股，之后 1 股递增 | 科创板代码 `688*`/`689*` 的单笔买入不得少于 200 股，201、205 等均合法 |
| `star_board_odd_lot_sell` | 余额不足 200 股时一次卖清 | 科创板卖出前持仓余额不足 200 股时，卖单数量必须等于全部余额 |
| `base_start_date` | 2019-12-31 | 账户实际起点不早于首个可用因子截面 |
| `start_date` | 2019-12-31 | 机器校验锚点；实际账户起点仍按因子首个可用截面动态后移 |
| `end_date` | 2026-08-17 | 本版 SPEC 审计时市场 matrix 水位；运行时不是固定上限，仍由 `end_policy` 动态解析 |
| `end_policy` | `dynamic_market_factor_watermark` | 市场水位封顶，按 factor×frequency 独立推演 |
| `missing_signal_policy` | `retry_daily_within_cycle_then_t_plus_1_close` | 计划日缺行或整行为空，在本周期内等下一个有效日；不前填、不清仓 |
| `suspension_retry` | `retry_daily_latest_signal` | 停牌订单每日重试；新周期信号覆盖旧目标 |
| `domain_ic` | 原始调仓周期序列 | 域内标准化 score 与持有期个股收益的 Pearson 相关系数，不套用 5/10/20/60/120 日伪窗口 |

### 3.5 指标集

统一截面周期为 5、10、20、60、120 个交易日。所有滚动指标要求完整 active 窗口；窗口内有 inactive 时该值为 NaN。

| 指标 | 输入与变换 | 方向 |
|---|---|---|
| 区间收益 `window_return` | `excess_nav[t]/excess_nav[t-h]-1` | 越高越好 |
| 夏普 `sharpe` | h 日超额日收益均值/样本标准差×√252 | 越高越好 |
| 卡玛 `calmar` | h 日复合收益年化/该窗口最大回撤绝对值；回撤<0.0001 时 NaN | 越高越好 |
| 波动率 `volatility` | h 日超额日收益样本标准差×√252 | 越低越好 |
| 最大回撤 `max_drawdown` | h 日超额净值相对历史峰值的最大跌幅绝对值 | 越低越好 |
| 乖离率 `bias` | 当前超额净值/h 日均值-1 | 状态量 |
| 趋势斜率 `trend_slope_t` | h 日对数超额净值对时间回归的斜率 t 值 | 越高越好 |
| 距新高 `new_high_distance` | 当前超额净值/h 日最高净值-1 | 越高越好 |
| 域内 IC `domain_ic` | 域内标准化 score 与本持有期个股收益的 Pearson 相关系数 | 原始周期序列 |
| 因子间相关性 `peer_score_spearman_mean` | 当日同域与其他池内因子的 score Spearman 均值，再取过去 h 日均值 | 状态量 |
| 持仓动量收益 `holding_momentum_return` | 先按股票计算 h 日后复权收盘收益，再按 T 日最新多头目标权重求有效股票加权均值 | 越高越偏动量 |
| 持仓非涨跌停反转 `holding_nonlimit_reversal` | 股票日对数收益在收盘触及涨停价或跌停价的日期剔除，过去 h 日求和后取负，再按目标权重聚合 | 越高越偏反转 |
| 持仓个股波动率 `holding_return_volatility` | 股票后复权日收益过去 h 日样本标准差，不年化，再按目标权重聚合 | 越低越好 |
| 持仓平均成交额 `holding_amount_mean` | 股票过去 h 日成交额算术均值，再按目标权重聚合；单位为元 | 越高越易交易 |
| 持仓成交额下限 `holding_amount_floor` | 股票过去 h 日最小成交额，再按目标权重聚合；单位为元 | 越高越易交易 |
| 持仓上涨广度 `holding_positive_breadth` | h 日收益严格大于 0 的目标持仓权重占当日有效目标权重比例 | 越高越偏多头扩散 |

股票滚动窗口最小有效观测数固定为 5→5、10→8、20→15、60→45、120→100；该组参数分别沿用短窗完整样本和 standard 20/60/120 日 momentum、reversal、volatility 因子口径。后复权价格仅在成交额大于 0 的交易日参与计算。六项指标均为 `daily_holdings` 作用域，输出日期与对应 sleeve 净值日期轴一致；目标尚未首次建立时为 NaN。

### 3.6 数据依赖注册参数

以下名称既是 matrix 注册键，也是 §4 确定性信号变换的显式输入；字段语义与水位以 §5 数据合约为准。

| 参数 | 用途 |
|---|---|
| `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 沪深300 PIT 成分 |
| `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 中证500 PIT 成分 |
| `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 中证1000 PIT 成分 |
| `ricequant_cn_all_market_trading_calendar_1d_is_open` | 交易日历 |
| `ricequant_cn_eq_stock_quote_1d_open` | 未复权开盘价 |
| `ricequant_cn_eq_stock_quote_1d_high` | 未复权最高价 |
| `ricequant_cn_eq_stock_quote_1d_low` | 未复权最低价 |
| `ricequant_cn_eq_stock_quote_1d_close` | 未复权收盘价与撮合 |
| `ricequant_cn_eq_stock_quote_1d_close_adj` | 后复权净值复核 |
| `ricequant_cn_eq_stock_quote_1d_volume` | 成交量约束 |
| `ricequant_cn_eq_stock_quote_1d_total_turnover` | 成交额复核 |
| `ricequant_cn_eq_stock_quote_1d_prev_close` | 前收盘价 |
| `ricequant_cn_eq_stock_quote_1d_adj_factor` | 复权因子 |
| `ricequant_cn_eq_stock_quote_1d_limit_up` | 涨停价 |
| `ricequant_cn_eq_stock_quote_1d_limit_down` | 跌停价 |
| `ricequant_cn_eq_stock_quote_1d_suspended` | 停牌标识 |
| `ricequant_cn_cs_st` | ST 标识 |
| `ricequant_cn_eq_stock_dividend_event` | 分红事件 |
| `ricequant_cn_eq_stock_split_event` | 送转事件 |
| `ricequant_cn_eq_index_quote_1d_close` | 域指数收盘价 |
| `gild_cn_eq_index_valuation_1d_free_float_mv` | 中证1800 子指数 T-1 自由流通市值权重 |

### 3.7 指标动量择时研究参数

| 参数 | 值 | 说明 |
|---|---|---|
| `timing_study_domains` | `csi300,csi500,csi1000` | 与 AI 专项一致，不研究 csi800、csi1800 |
| `timing_study_frequencies` | `weekly,monthly` | 周频、月频独立研究，不混合样本 |
| `timing_lookback` | 过去 1 个日历年，含当前日 | 因子只与自身当时已知的指标历史比较；最早有效日需覆盖完整一年 |
| `timing_percentile_method` | 平均秩时间序列分位 | 窗内至少 4 个有效观测，不做因子横截面分位 |
| `timing_signal_bins` | `(0,10%]→0`、`(10%,20%]→1`、…、`(80%,90%]→8`、`(90%,100%]→9` | 每 10% 历史分位一档，边界归入较低档；不按指标方向预先翻转 |
| `timing_forward_return` | 本次 T+1 close 至下次 T+1 close 的 sleeve 净超额 | 最后未完成区间按最新可得 sleeve 净值盯市并标记未完成 |
| `timing_bucket_weighting` | 档内有效因子等权 | 同时包含 traditional 与 current AI，不按类别二次加权 |
| `timing_bucket_missing_policy` | 空档按现金 | 当期档内无因子时收益为 0、净值保持、`factor_count=0`，不截断其他档 |
| `timing_bucket_comparability` | 完整持有期且十档各至少 1 个因子 | 只约束单调性、胜率和分类，不约束十档独立延伸 |
| `timing_extra_cost` | 0 | sleeve 已含股票层费率、滑点和限制交易，不重复扣费 |
| `timing_min_classification_periods` | 12 个调仓期 | 少于 12 个十档可比完整周期标记 `insufficient` |
| `timing_indicator_ic_frequency` | 每个交易日 | 每个有效日 T 都计算因子截面，不只取周末/月末调仓日 |
| `timing_indicator_ic_feature` | T 日因子自身过去一年指标历史分位 | 使用 `[T-1个日历年,T]` 内有效指标值的平均秩分位；要求完整一年跨度且至少 4 个有效观测；`domain_ic` 只使用 T 日收盘前已实现的最近一期值 |
| `timing_indicator_ic_standardization` | 不做额外横截面标准化 | 历史分位已把不同因子指标映射到统一 0～1 尺度；Spearman 会再次按截面排序，z-score 等单调变换不改变 IC |
| `timing_indicator_ic_forward_horizon` | weekly→5、monthly→20 个交易日 | T 日观察指标，T+1 close 为收益起点，退出日为 T+1 后第 5/20 个交易日 close |
| `timing_indicator_ic_label` | 未来 sleeve 净超额收益 | 未来区间必须完整且 sleeve 全程 active；尾部不足 5/20 日的截面不计算 |
| `timing_indicator_ic_method` | 截面 Spearman，平均秩 | 同日至少 3 个因子，指标或未来收益截面恒定时该日 IC 为 NaN |
| `timing_indicator_ic_cumulative` | 原始日频 IC 逐日算术累加 | 不做复利、不乘年化系数；全区间均值为所有有效原始日频 IC 的算术均值 |
| `timing_indicator_ic_cumulative_win_rate` | 截至 T 的 `IC>0` 比例 | 只统计有效原始日频 IC；IC=0 计为未胜，首个有效 IC 起输出历史序列 |
| `timing_indicator_ic_aggregation` | 子研究 IC 按信号日等权 | 聚合多个维度时先计算各子研究日频 IC，再在同一信号日对有效子研究等权；IC 不向前填充 |

适用组合由指标 scope 动态推导：八个日净值指标、六个日持仓市场指标与 `peer_score_spearman_mean` 各有 5、10、20、60、120 日五个周期，共 75 组；`domain_ic` 使用原始调仓周期序列且无伪造 horizon，共 1 组。3 个域 × 2 个调仓频率 × 76 个指标—周期组合，合计 456 套研究。

## 4. 信号定义与调仓

### 4.1 逐截面数据变换

对每个 `factor×domain×frequency`：

1. 在计划周末/月末信号日读取该日 PIT 域成员；
2. 剔除该日 ST、停牌和非正常交易股票；
3. 读取该因子的当日 score。计划日没有有效截面时，只在同一周期内逐交易日等待；
4. 将股票代码与域成员取交集，记录覆盖率但不以覆盖率比例拒绝计算；
5. 用域规模 N 确定 G 和 K；有效 score 少于 2K 或标准差为 0 时该截面 inactive；
6. 对有效 score 做域内总体标准化；
7. 标准化值从高到低取 Top K，从低到高取 Bottom K，各自等权；
8. 在信号日下一交易日收盘执行，单边费用 0.0015 并计 5bp 滑点；
9. Top 与 Bottom 独立逐日盯市。全样本结束后选择扣费期末净值较高的一侧作为展示多头；
10. 用选中侧净值除以域指数净值形成超额净值，并计算指标立方体。
11. 对每个净值日 T 取得 execution date 不晚于 T 的最新选中侧目标组合，先在股票层按 5/10/20/60/120 日窗口计算 §3.5 的六项市场状态，再按目标权重聚合；不得用当前指数成分替换历史目标持仓，也不得用调仓后的未来价格回填 T 日指标。

上述步骤的确定性实现只读取以下已注册 matrix：`ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member`、`ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member`、`ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member`、`ricequant_cn_all_market_trading_calendar_1d_is_open`、`ricequant_cn_eq_stock_quote_1d_open`、`ricequant_cn_eq_stock_quote_1d_high`、`ricequant_cn_eq_stock_quote_1d_low`、`ricequant_cn_eq_stock_quote_1d_close`、`ricequant_cn_eq_stock_quote_1d_close_adj`、`ricequant_cn_eq_stock_quote_1d_volume`、`ricequant_cn_eq_stock_quote_1d_total_turnover`、`ricequant_cn_eq_stock_quote_1d_prev_close`、`ricequant_cn_eq_stock_quote_1d_adj_factor`、`ricequant_cn_eq_stock_quote_1d_limit_up`、`ricequant_cn_eq_stock_quote_1d_limit_down`、`ricequant_cn_eq_stock_quote_1d_suspended`、`ricequant_cn_cs_st`、`ricequant_cn_eq_stock_dividend_event`、`ricequant_cn_eq_stock_split_event`、`ricequant_cn_eq_index_quote_1d_close`、`gild_cn_eq_index_valuation_1d_free_float_mv`。

### 4.2 代码方向声明

- score 越高进入 Top，越低进入 Bottom；不预先根据因子名称猜方向。
- Top/Bottom 都把非负目标权重换算为实际买入股数，不把 Bottom 解释成卖空。
- `domain_ic` 不因最终选中方向翻转，保留原始 score 与未来持有期收益的关系。
- 域基准是指数时间序列，不注册独立策略账户，不对域做等权聚合。

### 4.3 中间验证锚点

| 锚点 | 预期 | 失败处置 |
|---|---|---|
| A1 因子池 | 281 非 other + 28 current AI = 309；组合 SHA-256 与 §3.2 一致 | 停止，重新冻结清单 |
| A2 账户数 | 6,180 个候选账户，3,090 条选中多头序列 | 停止，检查注册维度笛卡尔积 |
| A3 域规模 | 同日 `300∪500=800`；`300∪500∪1000=1800` 且基础域两两无交集 | 停止，修 PIT 域解析 |
| A4 分组边界 | N=99→5，100→10，1000→10，1001→20 | 停止，修 group policy |
| A5 时序 | 任一信号只在下一交易日 close 首次成交 | 停止，前视错误 |
| A6 成本 | 单边综合费率 0.0015，另计 5bp/边滑点 | 停止，成本错误 |
| A7 方向 | 每个 cell 同时存在 Top/Bottom；选中侧终值不低于另一侧 | 停止，方向聚合错误 |
| A8 IC | 使用域内标准化 score 和执行 close→下次执行 close；尾部未完成期无 IC | 停止，修收益对齐 |
| A9 相关性 | 排除自身，相关系数范围 [-1,1]，只使用当时可见池内截面 | 停止，修相关性计算 |
| A10 向量等价性 | 限制交易样例与 RQAlpha 基准的净值日期轴一致，单位净值最大绝对误差≤0.001（10bp）；逐笔成交和期末持仓差异必须完整记录为诊断项，但不作为正式启用的硬门 | 禁用向量引擎，保留 RQAlpha 路径并修复净值差异 |
| A11 动量研究范围 | 309 因子池中有有效指标与未来 sleeve 区间的因子均可参与；不得只保留 AI 或固定 score_v 系列 | 停止，检查源 round 与因子过滤 |
| A12 动量研究组合数 | 300/500/1000 × 周/月 × 76 个指标—周期组合 = 456 | 停止，检查指标 scope 与 horizon |
| A13 动量信号时序 | 指标只与自身过去一年历史比较；未来收益严格从信号后下一交易日 close 开始 | 停止，前视错误 |
| A14 分档独立延伸 | 任一空档按现金，其他档继续；末段盯市不进入单调性统计 | 停止，修十档累计与统计样本门 |
| A15 指标 IC | 每个交易日 T 先计算各因子自身过去一年指标历史分位，不做额外横截面标准化；weekly/monthly 分别使用 T+1 close 起的未来 5/20 交易日净超额，Spearman 在 [-1,1]，累计值等于原始日频 IC 逐日和，累计胜率等于截至当日 `IC>0` 的比例 | 停止，修历史分位、日频截面、未来窗口、时点、累计值或胜率公式 |
| A16 持仓市场指标 | 六项指标只使用 T 日及以前股票行情与 execution date≤T 的最新目标；目标权重在有效股票上重归一，动量/反转/波动率/上涨广度范围与公式逐项复算一致 | 停止，修目标生效日、股票窗口或聚合分母 |

### 4.4 指标动量十档研究

对每个 `domain∈{csi300,csi500,csi1000}`、`frequency∈{weekly,monthly}`、已注册 `metric` 及其适用 `horizon`，完全复用 AI 专项已确认的确定性变换：

1. 以该频率周末/月末最后交易日 T 为指标信号日。日频指标读取 T 日值；`domain_ic` 只读取 `next_execution_date<=T` 的最新已实现值。
2. 对每个因子独立取 `[T-1 calendar year,T]` 的当时已知有效指标序列，计算当前值平均秩分位。历史跨度不足完整一年或有效观测少于 4 个时不生成信号。
3. 按 §3.7 映射为 0～9 档。0 始终表示该因子自身指标处于过去一年最低 10% 区间，9 表示最高 10% 区间；不按 metric direction 翻转。
4. 已完成区间使用 `excess_nav[E(T_next)]/excess_nav[E(T)]-1`；最后无下一同频信号的区间，只在最新共同净值日严格晚于 E(T) 时盯市并标记 `period_complete=false`。
5. 每档对当期有效 traditional 与 current AI 因子收益直接等权。空档收益为 0、净值保持不变；禁止为保证十档齐全而截断其他档或跨档填充。
6. 十档累计净值分别从 1 独立连乘并延伸至各自最新退出日。只有完整持有期且十档各至少一个因子的日期才计算十档累计净值 Spearman、精确递增/递减状态和稳定性分类。
7. 指标 IC 另走日频截面：对每个交易日 T，先把各因子的当日指标值转换为该因子在 `[T-1个日历年,T]` 内的平均秩历史分位；`domain_ic` 只向后查询 T 日收盘前已经实现的最近一期原始 IC 后再计算历史分位。历史窗必须覆盖完整一年且至少有 4 个有效值。不做额外横截面标准化，因为 Spearman 对 z-score 等单调变换不变。weekly 研究以 T+1 close 到其后第 5 个交易日 close 的 sleeve 净超额为标签，monthly 使用第 20 个交易日；未来窗口内 sleeve 必须全程 active。至少 3 个因子且历史分位、未来收益截面均非恒定才产生原始 IC。累计 IC 为按信号日排序后的原始日频 IC 算术累加；累计 IC 胜率为截至当日有效原始 IC 中严格大于 0 的比例；全区间 IC 均值为全部有效原始日频 IC 的算术均值。
8. 至少 12 个可比完整周期后才分类为 `stable_momentum`、`stable_reversal` 或 `unstable`；不足时为 `insufficient`。分类只作诊断，不注册 allocator。

## 5. 数据合约

### 5.1 因子结果

- 唯一入口：`quant_core.runtime.paths` 解析 `.data/factor/result/<category>/<name>/score.parquet`。
- 传统因子只允许 category 非 `other`；AI 只允许 §3.2 的 28 个冻结 code。
- 不消费 raw，不从 research 目录读取因子，不把 score 做跨日向前填充。
- 阿里云共享读取路径为 `/lakebase/data/factor/result`；任务产物只写 `/lakebase/panyue/`。

### 5.2 域与日历 matrix

| 用途 | matrix unique_name | 元数据水位 |
|---|---|---|
| 沪深300成员 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 2000-01-04～2026-08-17 |
| 中证500成员 | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 2000-01-04～2026-08-17 |
| 中证1000成员 | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 2000-01-04～2026-08-17 |
| 中证800成员 | 上述 300、500 同日并集 | PIT 派生 |
| 中证1800成员 | 上述 300、500、1000 同日并集 | PIT 派生 |
| 交易日历 | `ricequant_cn_all_market_trading_calendar_1d_is_open` | 1990-12-19～2026-12-31 |

### 5.3 行情、约束与事件 matrix

以下表格同时作为 `StrategyRunner` 的显式字段映射输入，禁止回退到 `default_mapping.yaml`：

| 用途 | rqalpha字段 | matrix |
|---|---|---|
| stock | `open` | `ricequant_cn_eq_stock_quote_1d_open` |
| stock | `high` | `ricequant_cn_eq_stock_quote_1d_high` |
| stock | `low` | `ricequant_cn_eq_stock_quote_1d_low` |
| stock | `close` | `ricequant_cn_eq_stock_quote_1d_close` |
| stock | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` |
| stock | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` |
| stock | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` |
| stock | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` |
| index 基准 | `close` | `ricequant_cn_eq_index_quote_1d_close` |

| 用途 | matrix unique_name | 元数据水位/限制 |
|---|---|---|
| 撮合 OHLC | `ricequant_cn_eq_stock_quote_1d_open/high/low/close` | 未复权，至 2026-08-17 |
| 研究复核 | `ricequant_cn_eq_stock_quote_1d_close_adj` | 后复权，至 2026-08-17 |
| 成交量/额 | `ricequant_cn_eq_stock_quote_1d_volume/total_turnover` | 至 2026-08-17 |
| 前收/复权 | `ricequant_cn_eq_stock_quote_1d_prev_close/adj_factor` | 至 2026-08-17 |
| 涨跌停 | `ricequant_cn_eq_stock_quote_1d_limit_up/limit_down` | 至 2026-08-17 |
| 停牌 | `ricequant_cn_eq_stock_quote_1d_suspended` | 稀疏 1=停牌；缺失=非停牌 |
| ST | `ricequant_cn_cs_st` | 稀疏 1=ST；缺失=非ST |
| 分红 | `ricequant_cn_eq_stock_dividend_event` | 事件流，至 2026-07-09 |
| 送转 | `ricequant_cn_eq_stock_split_event` | 事件流，至 2026-06-16 |

本节为用户确认的冻结全 RiceQuant 股票数据口径。基础股票行情不再读取 GILD；中证1800 基准权重仍使用已有 GILD 指数估值 matrix，不涉及股票成交撮合。

### 5.4 域指数基准

| 域 | 基准 |
|---|---|
| csi300 | `ricequant_cn_eq_index_quote_1d_close[000300.XSHG]` |
| csi500 | `ricequant_cn_eq_index_quote_1d_close[000905.XSHG]` |
| csi1000 | `ricequant_cn_eq_index_quote_1d_close[000852.XSHG]` |
| csi800 | `ricequant_cn_eq_index_quote_1d_close[000906.XSHG]` |
| csi1800 | 000906 与 000852 指数收益按 T-1 `gild_cn_eq_index_valuation_1d_free_float_mv` 动态合成 |

禁止用域成员等权收益、固定子指数等权或 T 日收盘后的市值权重替代域指数。

## 6. 回测约束

**目标模式**: `realistic`

### 6.1 价格约束 (PriceLimitConfig)

- mode: `matrix`
- limit_up_field: `ricequant_cn_eq_stock_quote_1d_limit_up`
- limit_down_field: `ricequant_cn_eq_stock_quote_1d_limit_down`

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `matrix`
- suspension.field: `ricequant_cn_eq_stock_quote_1d_suspended`
- volume_limit_pct: `0.05`
- slippage_bps: `5.0`
- 执行拒单进入 `retry_daily_latest_signal`；新信号覆盖过期目标。

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`
- st.field: `ricequant_cn_cs_st`
- delist.mode: `off`
- delist off 的偏差：历史退市事件可能使收益略高估；PIT 指数成分可降低但不能消除该偏差。

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `matrix`
- dividend.matrix_name: `ricequant_cn_eq_stock_dividend_event`
- split.mode: `matrix`
- split.matrix_name: `ricequant_cn_eq_stock_split_event`

> [历史经验] **[rqalpha_dividend_split_nav_bias]** — rqalpha 用未复权 close 估值，关闭分红和送转事件会永久漏记现金或股数；所有候选账户必须开启事件流，并用 close_adj 抽样复核。
> 来源: rqalpha_dividend_split_nav_bias.md | 类别: 失败经验（high）

### 6.5 费率与性能

- `RQAlphaPlusRunner(use_flat_rate_cost=True)` 注入平台单边综合费率 0.0015。
- 6,180 个候选账户在研究期允许使用 §6.6 的策略内批量向量引擎；每个账户仍有独立现金、持仓、待成交状态和净值，不得把多个 cell 混进同一资金账户。
- 正式批量前必须先通过 A10 等价性门控；任一样例净值日期轴不一致或单位净值最大绝对误差超过 0.001（10bp）时，向量引擎不得用于正式结果，回退到逐账户 `RQAlphaPlusRunner`。逐笔成交和期末持仓差异保留为诊断信息，不单独触发回退。

> [历史经验] **[rqalpha_dividend_event_performance]** — 分红/送转事件若未按证券预索引，会把多账户回测放大成 O(N) 扫描。bulk 前必须检查单 cell 耗时和事件查询复杂度。
> 来源: rqalpha_dividend_event_performance.md | 类别: 失败经验（high）

### 6.6 策略内批量向量引擎

向量引擎只属于 `factor_domain_monitor` 的 research 工具，不下沉到 `quant_core`，不作为其他策略的公共回测器。它复用 §4 的目标持仓生成结果，按 `domain×frequency` 批量计算该批次内所有 `factor×side` 独立账户：交易日维度保持顺序推进，同一交易日的账户和证券维度使用矩阵更新。

每个账户必须独立保存以下状态：现金、证券数量、当日不可卖数量、最新目标权重、待卖集合、待买/待调权集合、应收股息及实际起止日。状态转换固定如下：

1. 交易日前先按事件 matrix 处理送转、股权登记和股息到账；买入数量到下一交易日才可卖出；
2. 新执行日目标覆盖旧目标。目标外旧仓进入待卖，目标内证券进入待买/待调权；空目标表示按限制条件逐日清仓；
3. 停牌、无有效 close 或成交量为零时不成交，待办状态保留；卖出遇跌停、买入遇涨停时不成交，待办状态保留；
4. 当日同一账户、同一证券只申报一次，可成交数量取当日成交量 5% 与市价申报单笔 50,000 股上限的较小值。容量约束是逐日软限制：当日可部分成交或因不足最小申报量而零成交，账户本身不判失败，未达到最新目标的部分必须保留并在后续交易日重试；
5. 非科创板 A 股买入数量必须为 100 股整数倍。科创板单笔买入最低 200 股，超过 200 股后可按 1 股递增；当日容量小于 200 股时不得生成 1～199 股科创板买单。科创板卖出前持仓余额不足 200 股时必须一次性卖清；
6. 卖单先于买单。成交价为当日 close 加减 5bp 滑点并受涨跌停价夹取，买卖成交额各扣 0.0015；现金不足时不得透支；
7. 旧仓复牌可卖后，使用复牌日所属的最新周期目标重新配置释放的现金；如果跨过多个信号周期，不恢复过期目标；
8. ST 与停牌在信号截面用于候选池剔除；已持有股票后来进入 ST 不被强制按未来状态提前卖出，只在最新信号把它移出目标后按当日可交易条件递延卖出；
9. 每个账户在自身动态起点前和动态终点后不参与批量状态更新，不补现金净值历史。

向量引擎输出与逐账户路径兼容的 `nav.csv`、`benchmark_nav.csv`、`summary.json`、`statistic_all.csv`、`eligibility.parquet`、`sleeve_holdings.parquet`、`period_ic.parquet`，并额外写 `vector_engine_audit.json` 记录引擎版本、输入 hash、净值日期轴、单位净值误差、逐笔成交差异、期末持仓差异、等价性门控结果和耗时。正式聚合继续只从磁盘账户产物重建，不依赖进程内对象。

## 7. rqalpha 集成

### 7.1 Strategy 类骨架

```python
class Strategy(StrategyBase):
    strategy_code = "FACTOR_DOMAIN_MONITOR_V1"
    tags = {
        "category": "tool",
        "horizon": "W/M",
        "asset": "stock",
        "turnover": "mid",
    }

    def prepare(self, context):
        # 从冻结 registry snapshot 生成 execution_date -> target_weights。
        ...

    def init(self, context):
        context.target_map = self._target_map

    def handle_bar(self, context, bar_dict):
        # 执行最新目标并逐日重试停牌未完成委托。
        ...
```

### 7.2 handle_bar 频率

- frequency: `1d`
- `history_bars`: 否。信号与目标在 `prepare()` 中以前视安全方式生成。

### 7.3 调仓时点

- 不使用 scheduler；`handle_bar` 按预生成执行日 target map 自判。
- 周末/月末 T 或顺延有效日 D 产生信号，下一交易日使用 `matching_type=current_bar` 在 close 撮合。

> [历史经验] **[execution_timing_sensitivity]** — 短周期高换手策略对执行价高度敏感；T+1 close 是固定研究合约，不得为改善结果切到 T close 或 T+1 open。
> 来源: execution_timing_sensitivity.md | 类别: 失败经验

### 7.4 下单 API

- 目标仍由 `target_percent` 权重定义；执行层按当日总资产、当前持仓和 close 将目标差额确定性换算为股数，再使用 `rqalpha.apis.order_shares` 提交当日唯一一笔申报。申报数量取目标差额、当日成交量 5% 与 50,000 股三者约束后的合法值，未完成目标次日继续申报。
- 先将不在最新目标中的可卖持仓调至 0，再按目标等权下单。
- 只有目标数量实际全部成交或目标差额小于最小交易单位时才清除待办；拒单与部分成交必须逐日重试，直至完成或被更新信号覆盖。
- 不做空、不融资。

### 7.5 RQAlphaPlusRunner.run() 参数

```python
result = Strategy().run(
    start_date=resolved_factor_start_date,
    end_date=resolved_cell_end_date,
    initial_cash=100_000_000,
    benchmark="000300.XSHG",
    universe=[...],
    frequency="1d",
    matching_type="current_bar",
    stock_fields={...},
    index_fields={"close": "ricequant_cn_eq_index_quote_1d_close"},
    constraints=BacktestConstraints(...),
    use_flat_rate_cost=True,
    plot=False,
)
```

工具策略在 `RQAlphaPlusRunner` 之上按冻结的 `factor×domain×frequency×side` 参数表循环 6,180 次独立 `run()`；本地生成确定性任务清单，阿里云分片并行，结果按账户 code 合并。

### 7.6 批量执行入口

正式研究批量入口为 `exploration/vectorized_backtest.py`。入口先解析全部账户的动态水位与 §4 目标，再按域和频率分批执行 §6.6 状态机。`RQAlphaPlusRunner` 仍是语义基准和回退路径；向量入口不得修改因子池、域、分组、信号日期、交易费用、滑点、容量比例、申报上限、最小申报量或任何动态水位参数。所谓容量约束“降低硬度”只指部分成交/零成交后继续运行并逐日中继，不代表提高或删除 5% 参数。

## 8. 策略集声明

`all_factor_current_v1` 产生 309×5×2×2=6,180 个独立 long-only 候选账户；Top/Bottom 比较后形成 309×5×2=3,090 条选中多头序列。

| 类别 | 数量 | strategy_code 规则 | 用途 |
|---|---:|---|---|
| 主类 | 1 | `FACTOR_DOMAIN_MONITOR_V1` | contract smoke |
| 候选账户 | 6,180 | `FDM_{DOMAIN}_{FACTOR_ALIAS}_{WEEKLY|MONTHLY}_{TOP|BOTTOM}_V1` | 独立回测账户 |
| 选中多头序列 | 3,090 | 不另建资金账户 | 方向选择后的展示序列 |

`FACTOR_ALIAS` 必须由完整 factor code 确定性生成并在注册快照中保存；别名冲突直接失败，不添加随机后缀。

## 9. 回测区间与预期

### 9.1 区间与资金

| 参数 | 值 | 说明 |
|---|---|---|
| 全局研究下界 | 2019-12-31 | 用户既有确认口径 |
| 实际起点 | `max(2019-12-31, factor_first_value_date)` | 不生成因子开始前的现金历史 |
| 实际终点 | `dynamic_market_factor_watermark` | factor×frequency 独立推演，市场数据水位封顶 |
| 初始资金 | 100000000 | 每个候选账户独立 |
| frequency | 1d | 引擎逐日驱动，信号为周/月 |

本工具不设“必须赚钱”的目标。异常审阅范围：Sharpe 绝对值大于 4 标记 SUSPECT；最大回撤必须在 [0,1]；IC 与 Spearman 必须在 [-1,1]；Calmar 的有限异常跳升保留并核验分母，不人为截断。

### 9.2 研究产物

| 产物 | 内容 |
|---|---|
| `registry_snapshot.json` | 309 个完整代码、分类、来源子池、hash、域/参数/指标注册项 |
| `eligibility.parquet` | date×factor×domain 资格、覆盖率与原因 |
| `direction_selection.parquet` | top/bottom 终值与选中方向 |
| `sleeve_nav.parquet` | 3,090 条选中侧净值、域指数和超额净值 |
| `sleeve_holdings.parquet` | 执行日持仓和权重 |
| `ic_series.parquet` | 周/月持有期原始 IC |
| `score_spearman.parquet` | 因子间相关性滚动指标 |
| `metric_cube.parquet` | 所有指标×周期的统一长表 |
| `holding_market_metric_cube.parquet` | 六项多头目标持仓市场指标×五个周期的统一长表 |
| `holding_market_metrics_manifest.json` | 股票公式、matrix 水位、目标持仓源 hash、行数和日期覆盖审计 |
| `data_coverage.json` | 因子起止、缺失、域覆盖和动态截止日 |
| 标准账户目录 | NAV、positions、trades、summary、relay checkpoint |
| `vector_engine_audit.json` | 策略内向量引擎版本、输入 hash、批次耗时、等价性门控与回退记录 |
| `momentum_timing/signals.parquet` | 指标值、过去一年分位、0～9 档、下一期或末段盯市收益、完整期标记 |
| `momentum_timing/bucket_nav.parquet` | 456 套研究的十档因子数、周期收益、独立累计净值和空档状态 |
| `momentum_timing/monotonicity.parquet` | 十档可比完整周期的累计净值 Spearman 与精确单调状态 |
| `momentum_timing/indicator_ic.parquet` | 456 套研究的因子自身过去一年指标历史分位与未来收益的日频截面原始 IC、累计 IC、累计 IC 胜率、5/20 日未来窗口与截面因子数 |
| `momentum_timing/summary.parquet` | 456 套研究的样本数、十档期末净值、稳定率与分类 |
| `momentum_timing/manifest.json` | 源 r5 产物 SHA-256、方法参数、行数、日期覆盖与分类计数 |

### 9.3 Web 展示

在“策略 → 研究 → 因子多域多头监控框架”中提供独立“多维结果”和“动量研究”菜单页。“多维结果”复用 AI 框架已经确认的日期、因子/类别/域/频率/指标/周期筛选、排序与主题交互，并把六项 `daily_holdings` 指标放进同一个指标选择器，不新增专用图。“动量研究”复用 AI 专项页面的域、频率、指标、周期、个性化聚合和剔除交互，按本专项 manifest 动态展示 0～9 十档累计净值、指标 IC 和全组合滚动表。指标 IC 图左一轴显示普通数值格式的累计 IC，左二轴显示百分数格式的累计 IC 胜率，右轴显示百分数格式的原始日频 IC 向后 5 个有效交易日简单移动平均与全区间原始 IC 均值横线，平均原始 IC 数值直接写入图例。周频/月频选择分别对应未来 5/20 个交易日。任意维度聚合时先按子研究计算 IC，再按同一信号日等权，禁止前填 IC。两页均只读取本专项 `rounds/latest`，不得读取 AI 项目的 r6 结果冒充新框架结果；AI 专项仍按自身 manifest 展示原 0～3 四档。

## 10. 前视偏差清单

- [ ] 因子池存活者偏差：当前 309 因子回放历史，池本身是 2026-08-24 快照，只用于研究监控。
- [ ] 因子值可见性：只读取精确日期 score，不前填；财务因子的上游 PIT 安全由 standard factor 负责，本策略不重新解释原始财务日期。
- [ ] 域成员 PIT：信号日只使用当时可见的指数成分，禁止用当前成分回填历史。
- [ ] 域内标准化：必须在当期域、ST、停牌过滤后计算均值和标准差。
- [ ] T+1 close：信号 T 或顺延 D 均只能在下一交易日收盘成交。
- [ ] Top/Bottom 方向：全样本选择只用于展示，不能当成未来可交易方向；后续配置策略必须 walk-forward。
- [ ] IC 区间：只用执行 close 到下次执行 close，末尾未完成持有期不计算 IC。
- [ ] 指标窗口：T 日指标只使用截至 T 已实现的净值或已经结束的 IC 周期。
- [ ] 持仓市场指标：T 日只能使用 execution date≤T 的最新目标权重与 T 日及以前股票行情；缺值权重只能在当日有效股票中重归一，禁止读取未来成分或未来实际成交结果。
- [ ] 指标 IC 历史分位：每个因子只用 `[T-1个日历年,T]` 内当时已知的自身指标历史计算平均秩分位；禁止使用 T 后数据、当日全因子原值直接计算 IC，或把横截面 z-score 当成必需步骤。
- [ ] 因子相关性：只用当日同域截面，排除自身，不因未来停更回溯剔除因子。
- [ ] 动态水位：不同因子不互相截断；尾部停更不追加 inactive 清仓，历史周期内缺行按 D+1 close 顺延。
- [ ] 停牌递延：新周期必须覆盖旧目标，复牌后不得买入过期信号。
- [ ] 公司行动与费率：分红、送转、涨跌停、停牌、ST、容量、滑点和 flat-rate 均不可静默关闭。
- [ ] 多重检验：309×5×2×10×周期形成大量比较，监控结果不能直接挑最优后宣称样本外能力。
- [ ] 指标时间序列分位：每个因子只和自身过去一年当时已知的指标历史比较；禁止使用当日 309 因子的横截面排名或未来全年样本。
- [ ] 因子层收益标签：T 日信号只能对应 E(T) close 至 E(T_next) close 的未来净超额；禁止包含信号到执行之间的不可交易收益。
- [ ] IC 可见时间：`domain_ic` 只有在持有区间结束后可用，不能把尚未实现的本期 IC 用于本期分档。
- [ ] 分档独立延伸：空档只按现金保持自身净值，不能截断其他档、跨档填收益或要求 309 因子共同完整。
- [ ] 末段盯市：最后未完成区间只能按最新 sleeve 净值盯市并排除出单调性、胜率和分类样本。
- [ ] 指标 IC 日频时点：T 日指标只能对应 T+1 close 起的未来 5/20 个交易日净超额；禁止用 T close 同日成交收益、尾部不完整窗口、离散档位或累计分档净值代入 IC。
- [ ] 指标 IC 聚合：任意维度聚合先得到各子研究日频 IC，再对同一信号日的有效 IC 等权；禁止对 IC 向前填充或把不同日期拼成同一截面。
- [ ] 双重样本选择：动量研究使用 r5 全样本选中的多头方向，仍含方向选择偏差，不得直接注册可交易 allocator。

## 历史经验

| 标签 | 类别 | 注入位置 | 处置 |
|---|---|---|---|
| `structural_model_coverage_trap` | 失败（high） | §3.3 / §4.1 | 覆盖率保留诊断；组数分母不随因子缺值变化；只保留 2K 数量门 |
| `rqalpha_dividend_split_nav_bias` | 失败（high） | §6.4 | 强制开启分红/送转并以 close_adj 复核 |
| `rqalpha_dividend_event_performance` | 失败（high） | §6.5 | 批量前做 5 cell 性能门控 |
| `execution_timing_sensitivity` | 失败 | §7.3 / §10 | 固定 T+1 close |

检索记录：使用 `ExperienceRetriever(pipeline="auto-strategy-replicate", phase="spec")` 检索“A股截面多因子池、多域、周/月、Top/Bottom、覆盖率、批量账户、前视、成本、停牌、分红”；主进程过滤财务口径等弱匹配后注入以上四条。

## 版本记录

- `0.7.0`（2026-08-26）：按用户要求参考 standard momentum/reversal/volatility/liquidity 因子公式，新增六项多头目标持仓市场指标：持仓动量收益、剔除涨跌停反转、个股波动率、平均成交额、成交额下限和上涨广度。全部使用 5/10/20/60/120 日窗口及 execution date 已生效的最新选中侧目标权重，股票缺值只做当日有效权重重归一、不设覆盖率硬门；r5 已落盘 141,569,550 行持仓指标（3,090 个 cell，2019-12-31～2026-08-17），并完成 456 套指标动量研究（22,184,364 条信号、789,540 条十档净值、602,730 条日频指标 IC）。ATR 与换手率依赖的高低价/总股本 matrix 当前仅到 2026-07-08/2026-07-10，为避免把整套指标截短到 7 月，本版不纳入。
- `0.6.0`（2026-08-26）：按用户确认把日频指标 IC 的自变量由连续指标原值修正为与择时信号一致的“因子自身过去一年指标历史分位”。历史窗含 T 日、必须覆盖完整一个日历年且至少 4 个有效值；分位后不做额外横截面标准化，因为 Spearman 对单调变换不变。新增累计 IC 胜率序列，定义为截至当日有效原始 IC 中 `IC>0` 的比例，IC=0 计为未胜；Web 使用左二轴按百分数展示。r5 增量落盘 360,215 条、276 个研究组合，信号日期覆盖 2021-01-07～2026-08-07；累计 IC 最大复算误差约 `1.21e-13`，累计胜率误差为 0，各研究全区间平均 IC 为 -5.32%～6.22%。
- `0.5.0`（2026-08-26）：按用户要求把动量研究详情的“历史单调性稳定度”图替换为日频指标 IC。每个交易日以因子为截面计算连续指标原值与未来 sleeve 净超额的平均秩 Spearman；周频研究使用 T+1 close 起的未来 5 个交易日，月频使用未来 20 个交易日，至少 3 个有效因子且未来窗口必须完整、全程 active。新增原始日频 IC、累计 IC（逐日算术和）和全区间均值口径；聚合维度按同一信号日的子研究 IC 等权且不前填。r5 增量落盘 427,635 条、276 个研究组合，信号日期覆盖 2020-01-07～2026-08-07；Web 将原始日频 IC 显示为向后 5 个有效交易日简单移动平均并在右轴按百分数展示，在图例中显示全区间原始 IC 均值，累计 IC 左轴保留普通数值。十档净值、单调性产物与分类字段继续保留。
- `0.4.0`（2026-08-26）：按用户要求将本专项指标择时由四档改为十档，每 10% 的因子自身过去一年历史分位映射为信号 0～9；档内因子等权、空档现金、末段盯市、完整期比较、12 期分类门槛及 276 套研究组合均不变。Web 和聚合 API 改为读取 manifest 动态档位，保证本专项展示十档而 AI 专项保留原四档。r5 重算完成：13,006,524 条信号、471,840 条十档净值、43,062 个十档齐全的完整可比周期，结果截止 2026-08-17；全部信号经逐行公式审计零偏差，276 组均分类为 `unstable`。
- `0.3.0`（2026-08-25）：按用户要求将 AI 专项已经确认的指标动量四档研究等价扩展到 309 因子池。研究域固定为沪深300、中证500、中证1000，周/月双频、过去一年因子自身指标分位、0～3 四档、下一期净超额、空档现金、末段盯市、276 套组合、个性化聚合与剔除交互全部保持一致；产物和 Web API 只读取本专项 r5，不复用 AI 专项 r6。2026-08-26 完成 r5 全量计算与审计：13,006,524 条信号、188,736 条四档净值、46,357 个完整可比周期，结果截止 2026-08-17；实际进入信号的 306 个因子包括 278 个传统因子和全部 28 个 current AI。
- `0.2.4`（2026-08-25）：按用户确认将向量等价性正式硬门调整为净值日期轴一致且单位净值最大绝对误差不超过 0.001（10bp）；逐笔成交和期末持仓差异仍完整记录用于诊断，但不再要求逐项精确一致，也不单独阻止正式批量回测。
- `0.2.3`（2026-08-25）：按用户补充固化 A 股申报数量硬约束：普通 A 股买入为 100 股整数倍；科创板单笔买入最低 200 股、超过部分按 1 股递增，持仓余额不足 200 股时卖出必须一次卖清；默认市价申报单笔不超过 50,000 股，并沿用现有回测同一证券每日只申报一次的频率。容量 5% 作为逐日成交上限而非账户失败硬门，部分或零成交保留最新目标并逐日重试；同时修正逐账户基准误将容量拒单视作完成的问题。
- `0.2.2`（2026-08-25）：门控确认 GILD 股票基础字段除 close 外未落 matrix、旧路径的 5% 容量限制未实际生效；按用户确认将股票 OHLCV、成交额、前收、复权、限制交易和事件全部统一为 RiceQuant，不补建或对齐 GILD，并要求重建逐账户基准。
- `0.2.1`（2026-08-25）：曾拟固化 GILD/RiceQuant 混合股票行情；因门控发现 GILD 必需字段缺失而未进入正式回测，已由 0.2.2 取代。
- `0.2.0`（2026-08-24）：增加仅供本策略使用的批量向量回测引擎合约；所有研究参数不变，明确停牌、涨跌停、容量、T+1、分红送转和跨周期复牌恢复的独立账户状态机，并以 RQAlpha 逐日一致性作为正式启用硬门。
- `0.1.0`（2026-08-24）：新建传统+AI 全因子多域监控框架；冻结 281 个非 other traditional standard factor 与 28 个 current AI 股票因子，共 309 个；其余固定回测和指标口径继承 AI 专项框架。
