# SPEC — factor_domain_top10_rotation

> **用途**: 沪深300域内，按“20D 多头超额净值趋势 + 20D 因子间低相关”周频选择 Top10 因子子策略，并穿透合并股票持仓的可交易回测合约。
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `FDT10_ALL_CSI300_W20_V1`
> - **strategy_name**: `因子域低相关趋势Top10-全部因子`
> - **author**: `panyue`
> - **version**: `0.1.1`
> - **category**: `rotation`
> - **horizon**: `W`
> - **asset**: `stock`
> - **turnover**: `high`
> - **description**: `沪深300域内按20D TOP多头超额趋势与低相关等权合成，周频选择Top10因子并穿透合并股票持仓`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_designed`
> - **策略族**: `factor_domain_rotation`
> - **研究类型 (research_type)**: `allocator_research`
> - **pipeline_method**: `auto-strategy-replicate / factor_domain_low_corr_trend`
> - **当前状态**: `spec_confirmed`

## 1. 来源与用户确认

用户于 2026-08-27 明确要求：沪深300域、周度调仓、20 个交易日指标回看窗口、选择 Top10 因子子策略，并分别对 AI 因子域和全部因子域进行回测；最终 HTML 同时展示净值、相对沪深300净值、相对 Remote Score V3 沪深300 Top30 多头策略净值。

现有 `factor_domain_monitor` 与 `ai_factor_domain_monitor` 的 `selected-long` 方向由全样本 Top/Bottom 期末净值选择，直接用于 allocator 会产生方向选择前视。用户已确认本项目采用独立、可交易口径：

1. 只使用每个 standard 因子的 **TOP 多头 sleeve**，不使用全样本 `selected_side`；
2. 组合分数为 50% 趋势斜率截面百分位 + 50% 低相关截面百分位；
3. Top10 因子等权预算，穿透到股票层后合并重复股票；
4. T0 周末信号、T+1 收盘成交；
5. Remote Score V3 使用项目既有的沪深300月度 Top30 等权多头口径。

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **数据妥协事件**: 无；回测区间按策略、沪深300与 Remote Score V3 的共同数据水位解析，不改变 20D 窗口或 Top10 参数。

## 2. 策略逻辑

### 2.1 研究假设

- TOP 多头 sleeve 最近 20 个交易日相对沪深300净值趋势越强，表示该因子当前在目标域内处于较强的收益延续状态。
- 因子 score 与同域其他因子的平均 Spearman 越低，表示其股票排序与同池其他因子重复度越低；在趋势相同条件下优先低相关因子可减少重复暴露。
- 两个指标先分别做同日因子截面百分位排名，再等权合成，避免量纲差异导致任一指标机械支配。

### 2.2 失效条件

- 因子池存在当前已知的存活者偏差；本回测不声称还原历史时点当时可注册的因子集合。
- 多个因子可能共享原始数据或模型标签，低 score Spearman 不保证股票收益或风险暴露独立。
- 周频选择会增加换手；费率、滑点、成交量、停牌与涨跌停限制可能吞噬纸面优势。
- Remote Score V3 数据水位早于主因子池时，比较区间受其水位约束。

## 3. 参数词汇表

| 参数 | 值 | 约束 |
|---|---:|---|
| `domain_code` | `csi300` | 信号日使用沪深300 PIT 成分 |
| `all_factor_pool_id` | `all_factor_current_v1` | 281 个非 other standard + 28 个 current AI，共 309 个 |
| `all_factor_pool_sha256` | `f0bcfdec565568fc1db17265e5929bfd3726fa42c7fab481bcf208dbdde2b14b` | 代码排序逐行哈希 |
| `ai_factor_pool_id` | `current_internal_ai_v3` | 28 个 A 股股票轴 AI 因子 |
| `ai_factor_pool_sha256` | `c5adb62971b7c4685b6a25e33ad872feed89ba999c2af55ef738f60f50bbc733` | 代码排序逐行哈希 |
| `factor_side` | `top` | 禁止全样本 Top/Bottom 择向 |
| `factor_sleeve_group_policy` | `adaptive_5_10_20` | 沪深300通常为10组，TOP持有 `ceil(N/10)` |
| `factor_sleeve_weighting` | `equal_weight` | sleeve 内有效股票等权 |
| `metric_lookback` | `20` 个交易日 | 完整窗口，不压缩缺值日 |
| `trend_weight` | `0.5` | 截面百分位后合成 |
| `low_correlation_weight` | `0.5` | 使用 `-peer_score_spearman_mean` 的截面百分位 |
| `factor_top_n` | `10` | 两项指标及当期 TOP 目标均有效才可参选 |
| `factor_weighting` | `equal_weight` | 每个入选因子预算 10% |
| `stock_target_merge` | `sum_then_normalize_if_needed` | 同股权重相加；正常目标总和为1，仅浮点误差时归一 |
| `rebalance_frequency` | `weekly` | 每周最后一个交易日 T 计算 |
| `execution_lag` | `1` 个交易日 | T+1 收盘执行 |
| `single_side_cost` | `0.0015` | 买卖对称、含印花税、纯比例 |
| `slippage_bps` | `5.0` | 主策略单边滑点 |
| `initial_cash` | `100000000` | AI/全部域账户相同 |

### 3.1 截面排名与确定性并列规则

在信号日 T、同一因子池内，仅保留以下三项均有效的因子：

1. TOP 多头 sleeve 的 20D `trend_slope_t`；
2. 同池 20D `peer_score_spearman_mean`；
3. T 日形成且于 T+1 执行的 TOP 股票目标。

定义：

```text
trend_pct_i(T)   = rank_pct_ascending(trend_slope_t_i(T))
low_corr_pct_i(T)= rank_pct_ascending(-peer_spearman_mean_i(T))
composite_i(T)   = 0.5 * trend_pct_i(T) + 0.5 * low_corr_pct_i(T)
```

`rank_pct` 使用平均秩；综合分数相同时按 `factor_code` 升序稳定打破。有效候选不足10个时不生成新目标、延续上一实际目标；首次有效目标前持有现金。

### 3.2 趋势斜率 t 值

令 TOP sleeve 扣除股票层费率与滑点后的净值为 `NAV_i`，沪深300价格净值为 `B`，`X_i=NAV_i/B`。对截至 T 的最近20个完整交易日 `log(X_i)` 回归：

```text
y_j = a + b * j + e_j, j=0..19
trend_slope_t = b / se(b)
```

窗口内任一天未 active、`X_i<=0` 或残差标准误为0时，T 日该因子趋势指标无效。指标只使用截至 T 的净值，不使用 T+1 收益。

### 3.3 因子间相关性均值

每个交易日 T 在沪深300 PIT 有效成员内，对各因子 raw score 独立做 `ddof=0` 标准化和平均秩；目标因子与池内其他因子按共同有效股票计算 Spearman，去掉自身对角线后求均值；最后对最近20个交易日做简单平均。AI 域只与28个 AI 因子互比，全部域只与309个因子互比。低相关方向明确为 `-mean_spearman`。

## 4. 信号定义 + 调仓

1. 由 `ricequant_cn_all_market_trading_calendar_1d_is_open` 确定每周最后交易日 T，收盘后读取截至 T 的20D指标。
2. 按 §3.1 在各自因子池选择 Top10 因子子策略。
3. 每个因子使用其 T 日沪深300 TOP sleeve 股票等权目标；该目标由 PIT 成分、`ricequant_cn_cs_st` 与停牌状态过滤，因子预算等权为10%。
4. 对重复股票权重求和，形成唯一股票目标快照。
5. 将目标映射至下一交易日 E(T)，在 E(T) close 使用完整目标持仓事件下单。
6. 停牌、涨跌停或容量导致的未成交订单逐日按最新目标重试；新周目标覆盖旧 pending；持有期现金分红与拆股分别由 `ricequant_cn_eq_stock_dividend_event`、`ricequant_cn_eq_stock_split_event` 入账。
7. 不在信号日成交，不把执行日收盘后的信息用于本次目标。

## 5. 数据合约

### 5.1 standard 因子与冻结研究证据

- 因子 raw score：`MatrixAdapter.get_factor_score(<category>/<factor_code>, T=...)`，物理来源为 `paths.factor.result`；禁止直接消费 raw。
- 因子池与 category/path 解析：统一状态库 `factor_standard` 注册快照；round 内冻结代码、category、score 水位与 SHA-256。
- TOP sleeve 重算：复用 `factor_domain_monitor` 已通过 RQAlpha 等价性门控的 `factor_domain_vector_v1@1.1.1`，仅计算 `csi300/weekly/top`，输入仍是 standard score + matrix；不读取其 `selected-long` 净值。
- 20D peer Spearman：使用两个 monitor 已冻结且无方向选择的日度 Spearman 证据，并在 round 内记录源文件 SHA-256、pool hash、domain 与 horizon 过滤条件。该证据只含截至各日期 T 的 score 截面及滚动窗口，不含未来收益。

> 当前 round 是用户指定 monitor 的研究联动回测，不直接进入 standard。若未来标准化，须将 TOP sleeve 与 peer Spearman 构建逻辑内联到本项目或下沉为业务无关公共 API，standard 包不得依赖其他 research 目录（P5）。

### 5.2 matrix

| 用途 | matrix |
|---|---|
| 沪深300 PIT 成分 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` |
| 交易日历 | `ricequant_cn_all_market_trading_calendar_1d_is_open` |
| 上市日期静态属性 | `ricequant_cn_cs_basicinfo_listed_date` |
| 未复权 OHLC | `ricequant_cn_eq_stock_quote_1d_open/high/low/close` |
| 复权净值复核 | `ricequant_cn_eq_stock_quote_1d_close_adj` |
| 成交量/额 | `ricequant_cn_eq_stock_quote_1d_volume/total_turnover` |
| 前收/复权因子 | `ricequant_cn_eq_stock_quote_1d_prev_close/adj_factor` |
| 涨跌停 | `ricequant_cn_eq_stock_quote_1d_limit_up/limit_down` |
| 停牌/ST | `ricequant_cn_eq_stock_quote_1d_suspended` / `ricequant_cn_cs_st` |
| 分红/拆股 | `ricequant_cn_eq_stock_dividend_event` / `ricequant_cn_eq_stock_split_event` |
| 沪深300基准 | `ricequant_cn_eq_index_quote_1d_close[000300.XSHG]` |

### 5.3 Remote Score V3 对照

- 因子：`REMOTE_HY_SCORES_V3`，standard result 物理名 `other/remote_hy_scores_v3`。
- 域：信号日沪深300 PIT 成分。
- 频率：月末最后交易日信号。
- 选股：raw score 最高30只，等权多头。
- 执行：T+1 close。
- 成本：项目既有对照口径为单边0.0015；单独展示，不混入主策略收益。
- 数据水位：当前 score 观测至 2026-06-24；最终比较区间不得越过该水位。

## 6. 回测约束

**主策略目标模式**: `strict`

- `price_limit.mode=matrix`：`ricequant_cn_eq_stock_quote_1d_limit_up/limit_down`
- `suspension.mode=matrix`：`ricequant_cn_eq_stock_quote_1d_suspended`
- `volume_limit_pct=0.05`
- `slippage_bps=5.0`
- `st.mode=matrix`：`ricequant_cn_cs_st`（信号过滤）
- `delist.mode=off`：PIT 指数成员降低但不能完全消除退市偏差
- `dividend.mode=matrix`：`ricequant_cn_eq_stock_dividend_event`
- `split.mode=matrix`：`ricequant_cn_eq_stock_split_event`
- `use_flat_rate_cost=True`，`single_side_cost=0.0015`
- 市价单、`matching_type=current_bar`、日频事件引擎

## 7. rqalpha 集成

- 目标持仓由确定性研究阶段生成 `HoldingPlan`，每个事件是 T+1 的完整股票目标快照。
- 股票层统一使用 `RQAlphaPlusRunner` 回放；不把十个 sleeve 的预计算净值简单平均作为最终策略净值。
- 固定历史区间的全量回放直接调用 `RQAlphaPlusRunner`，不启用 `HoldingPlanBacktestRunner` 的逐日日终中继检查点。中继 runner 只用于未来新增水位后的可恢复增量更新，不能给一次性全量回放附加 6,000 余次状态序列化开销。
- 直接全量入口与中继入口使用同一个确定性 HoldingPlan 执行器、相同 universe、matrix、费用和撮合约束。正式切换前以全部因子域完整账户做逐日净值门控：日期轴必须一致，单位净值最大绝对偏差必须为 0；2026-08-29 实测直接入口耗时 541.41 秒，中继入口产物逐日最大偏差 0、期末偏差 0、成交笔数均为 54,752。
- 两个主账户与 Remote V3 对照账户独立资金、独立成交和独立成本。
- `handle_bar` 频率为 `1d`；通用 HoldingPlan 执行器使用 `order_target_percent` 提交完整目标权重。
- run() 参数冻结为 `start_date=2019-12-31`、`end_date=2026-06-24`、`initial_cash=100000000`、`frequency=1d`、`matching_type=current_bar`。
- benchmark=`000300.XSHG`；index close 映射为 `ricequant_cn_eq_index_quote_1d_close`。
- 每个 round 保存因子池快照、输入哈希、每周因子选择、HoldingPlan、RQAlpha 产物、直接入口等价性门控和审计报告。

## 8. 子策略

| 类名 | strategy_code | 因子池 | 描述 |
|---|---|---:|---|
| `AllFactorDomainTop10Strategy` | `FDT10_ALL_CSI300_W20_V1` | 309 | 全部当前因子域低相关趋势Top10 |
| `AiFactorDomainTop10Strategy` | `FDT10_AI_CSI300_W20_V1` | 28 | 当前AI因子域低相关趋势Top10 |

## 9. 回测区间与预期

- `start_date`: `2019-12-31`；首个有效20D周频信号前保持现金。
- `end_date`: `2026-06-24`，等于当前 `min(沪深300行情水位, 两个主策略可执行水位, REMOTE_HY_SCORES_V3 水位)`；不得向后前填 Remote V3 score。
- HTML：`tmp/factor_domain_top10_rotation_backtest.html`。
- 必含：三条绝对净值、两个主策略相对沪深300净值、两个主策略相对 Remote V3 净值、回撤、年度收益、核心绩效表、换手/成本、每周 Top10 因子明细、因子选择频次与数据/前视审计说明。
- 本项目为自研策略，无外部研报数值锚点；结果合理性由 SPEC↔代码、时点、费率、计划事件、成交约束、净值恒等式和双基准对齐审计判定，不以收益高低作为 PASS 条件。

## 10. 前视偏差清单

| # | 风险 | 防御 |
|---|---|---|
| 1 | monitor 全样本择向 | 只重算 TOP sleeve，禁止读取 selected-long 作为趋势输入 |
| 2 | 20D 指标使用 T+1 收益 | 指标窗口截止 T，T+1 只负责执行 |
| 3 | 因子相关性混入未来 score | 每日 T 仅用 T 日及之前20个交易日 |
| 4 | 当前沪深300成分回填历史 | 每个 T 读取 PIT 成员 matrix |
| 5 | 因子池历史存活者偏差 | 冻结并披露当前池，不把结果解释为历史可发现策略 |
| 6 | TOP10 组合简单平均 sleeve NAV | 穿透股票目标，统一账户撮合与成本 |
| 7 | Remote V3 数据水位外推 | 共同水位截止，禁止 score 前填到水位之后 |
| 8 | 调仓时点 / 信号日定义泄露 | 周末 T0 只生成信号，HoldingPlan execution_date 强制为下一交易日 T+1 |

## 版本记录

- 2026-08-29 (v0.1.1) — 修正固定历史全量回放的执行入口：直接调用标准 `RQAlphaPlusRunner`，不再误用带逐日日终检查点的中继包装。全部因子域全区间门控显示直接入口约 9 分钟完成，并与原中继产物 1,568 日净值逐日完全一致（最大绝对偏差 0，成交笔数同为 54,752）；中继 runner 仅保留给未来水位增量更新。
- 2026-08-27 (v0.1.0) — 用户确认“高趋势 + 低相关、各50%、TOP多头、Top10因子等权、股票层穿透、周频T+1 close、双域、Remote HY Score V3月度Top30对照”的独立回测口径；禁止复用 monitor 全样本 selected-long。
