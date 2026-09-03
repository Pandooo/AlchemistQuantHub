# SPEC — ai_factor_domain_monitor

> **用途**: 人与助理在动代码之前对齐逻辑的“合约文件”。
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `AI_FACTOR_DOMAIN_MONITOR_V1`
> - **strategy_name**: `AI因子多域多头监控框架`
> - **author**: `panyue`
> - **version**: `0.13.0`
> - **category**: `tool`
> - **horizon**: `W/M`
> - **asset**: `stock`
> - **turnover**: `mid`
> - **description**: `以可注册AI池、域、参数和指标构建因子域内多头监控立方体`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `tool_framework`
> - **来源报告**: —
> - **文献ID**: —
> - **策略族**: `ai_factor_dynamic_research`
> - **研究类型 (research_type)**: `monitor_research`
> - **pipeline_method**: `auto-strategy-replicate / multi_domain_registry_research`
> - **当前状态**: `momentum_percentile_ic_complete`（r6 四档净值保持不变；已生成 360,217 条历史分位日频指标 IC，并完成累计 IC、累计胜率与 Web 三轴图验收）

## 1. 来源

本项目为自研工具框架，无原始研报。需求来自用户于 2026-08-16 提出的新 AI 因子策略研究：旧 `factor_momentum_tracking` 在样本外跟踪中暴露出单一、固定动量指标难以稳定获取超额的问题，因此先构建可扩展的多域、多周期、多指标监控底座，再独立研究动态配置策略。

用户确认记录：

1. 研究拆为两个独立项目：本项目只负责监控工具；后续另建 `rotation/ai_factor_dynamic_momentum` 研究可交易的动态配置策略。
2. v1 AI 池最初使用 StateIndex 中 lifecycle=`registered` 的 31 个 `internal_ai_*` standard factor，不纳入 12 个 retired 重复槽位和 10 个 remote 替代源；后续 AI 池由注册方法动态调整。
3. v1 域使用沪深300、中证500、中证1000，以及确定性派生的中证800和中证1800。
4. 2026-08-17 用户推翻旧日频固定高分组口径：每个因子—域同时研究周末与月末两种信号；信号后的下一交易日收盘成交。
5. 每个调仓周期只计算最高分组与最低分组两个非负权重股票账户；两者都是真实可买的 long-only 候选，不构造卖空账户。全样本扣费后累计净值较高的一侧定义为该因子—域—频率的研究期多头方向，最终展示只保留该侧净值。
6. 域的作用固定为信号前的 PIT 股票池过滤；完成域成分、ST、停牌过滤后，因子 score 在该域当期截面重新标准化，再排序并计算 IC。
7. 停牌递延：调仓执行日无法卖出或买入的股票进入待执行队列，后续逐交易日重试；若跨过新的调仓周期，复牌时只执行最新信号对应的目标。
8. IC 按调仓周期计算，收益区间为本期计划买入收盘到下期计划卖出收盘；当时曾要求方向调整后的 IC 均值和 IC 胜率，已被 2026-08-20 的第 18 项确认覆盖，当前只把原始 IC 序列作为统一指标。
9. 初始要求回测到 2026-06-30；因当时 31 个外部 score 无法统一补齐，用户于 2026-08-17 选择先回测到 2026-05-29（5 月最后一个交易日）。
10. 2026-08-16 construct checkpoint：确认单日成交量上限 5%、单边滑点 5bp，以及指标窗口必须全程 active；窗口内出现 inactive 时指标记为 NaN。
11. 2026-08-17 基准口径统一：域基准只使用官方宽基指数或官方子指数合成，不注册 benchmark cell。单指数域直接使用官方宽基指数，组合域按子域官方指数上一交易日自由流通市值动态合成。用户明确 `csi1800=csi300∪csi500∪csi1000=csi800∪csi1000`，未来 `csi3800=csi1800∪csi2000`。
12. 2026-08-18 用户确认从 AI 池剔除 `INTERNAL_AI_SCORES_CITIC1_HY_PUBLIC`：该实体的资产轴是中信一级行业而非 A 股个股，不能进入股票域回测。当前过渡池改为 30 个股票轴因子；用户提供新清单后必须注册新池快照，不覆盖本快照。
13. 2026-08-18 用户要求底层数据更新后把所有因子多头净值连续更新到最新交易日。若某账户已经计算到旧截止日，后续计算必须保持实际持仓、现金、最新目标、停牌递延队列、费用和公司行动连续；不得把 `--skip-existing` 当成净值中继，也不得从空仓重新起算后直接拼接。
14. 2026-08-18 用户以下载交接包为唯一合法 AI 因子清单：factor standard 域共 29 个 registered 实体；其中 `INTERNAL_AI_SCORES_CITIC1_HY_PUBLIC` 是合法的中信一级行业轴因子，但不属于 A 股股票轴，因此新的 `current_internal_ai_v3` 股票回测池固定为其余 28 个因子。旧 v2 快照和历史 r4 结果保持不可变，包外 `INTERNAL_AI_*` 实体统一 retired。
15. 2026-08-18 用户要求启动 2020 年至今的完整回测、统计并更新 Web，并确认当时市场数据水位为 2026-08-17。该日期只保留为数据审计锚点，不再作为代码或策略参数中的固定终点。
16. 2026-08-18 用户进一步确认回测终点必须按“市场数据水位 + 因子值水位”动态推演，且按因子与调仓频率独立确定：市场数据水位只负责封顶；若因子没有覆盖最新周末/月末信号日，则账户保留最后一个有效信号形成的持仓，回测到下一周末/月末后结束，不生成尾部 inactive 清仓。周频与月频因此可以有不同截止日。
17. 2026-08-20 用户确认取消 85% 截面覆盖率硬门：覆盖率只作为诊断字段；信号只要求有效分数足够构成互不重叠的 top K 与 bottom K，即 `valid_score_count >= 2K`。该变更不修改域规模 N、组数 G 或每侧目标数 K 的定义。
18. 2026-08-20 用户确认技术指标收敛为区间收益、夏普、卡玛、波动率、最大回撤、乖离率、趋势斜率、距新高、域内 IC、与其他 AI 因子的域内 Spearman 相关性均值。卡玛保留 5/10/20/60/120 日标准年化结果，不截断异常跳升点；IC 与 Spearman 都注册为普通指标并在 Web 同一指标图中切换，不新增专用图。IC 必须在域成员、ST、停牌过滤后重新标准化 score 再计算。
19. 2026-08-20 用户指出覆盖率口径变化只影响命中过旧硬门的因子—域—频率单元，不应全量重算所有候选净值。r6 采用账户级复用：未受影响账户沿用 r5 完整回测产物，只重算受影响的 top/bottom 候选；聚合阶段必须把旧资格表确定性投影到 v3 诊断字段，且不得改写复用账户的 NAV、持仓、成交或费用。
20. 2026-08-20 用户确认回测起点不得早于因子首次可用分值日：每个 factor×frequency 账户从不早于全局研究下界的首个实际因子分值日开始。若计划周末/月末信号日没有 score 行或该日股票 score 整行为空，则不生成 inactive 清仓目标；调度器逐交易日寻找当前周期内下一个有效 score 截面 D，在 D 生成信号，并严格于 D+1 交易日收盘成交。用户选择安全口径 A，禁止 D 日收盘同日成交。
21. 2026-08-23 用户启动指标动量择时研究：只研究沪深300、中证500、中证800三个域；对所有已注册指标及其适用截面周期，分别在周频、月频信号日计算当前指标在该因子自身过去一年的时间序列分位，按 25% 一档映射为 0～3 信号；随后以各档 AI 因子多头 sleeve 的下一调仓区间净超额收益做简单等权回测，观察四档累计净值的单调性和历史单调序列稳定性，并在研究详情新增独立 Web 菜单页。
22. 2026-08-23 用户将指标动量择时研究的第三个域由中证800替换为中证1000：研究域固定为沪深300、中证500、中证1000；因子档内聚合、周/月双频、指标—截面周期集合与四档回测口径均保持不变。该变更只影响指标动量择时研究，不从 `broad_v1` 多域监控注册表删除中证800。
23. 2026-08-24 用户确认指标择时净值不要求因子或四档完整：每个信号档独立更新，当期无有效因子的档位按空仓处理、净值保持不变并记录因子数为 0；最后一个尚未到下一调仓执行日的持有区间，按最新可得 sleeve 净值盯市并标记为未完成。单调性、胜率和分类等判断只使用四档均有因子且持有区间完整的日期。Web 个性化聚合不得再由最短子研究的终点截断，较早结束的子序列在后续日期按现金保持净值。
24. 2026-08-26 用户要求把动量研究详情中的“历史单调性稳定度”图替换为日频“指标 IC”图：每个交易日 T 以因子为截面计算连续指标原值与未来 sleeve 净超额的 Spearman；周频研究使用 T+1 close 起的未来 5 个交易日，月频研究使用未来 20 个交易日。图左轴显示累计 IC，右轴显示原始日频 IC 与全区间 IC 均值横线。四档净值、单调性产物和分类字段保留。
25. 2026-08-26 用户确认原始日频 IC 在图上噪声过大，要求右轴改为向后 5 个有效交易日简单移动平均并按百分数显示，把全区间原始 IC 均值直接展示在图例中；累计 IC 左轴保留普通数值格式。底层原始 IC、累计 IC 和均值计算口径不变。
26. 2026-08-26 用户进一步确认指标 IC 应检验与择时信号一致的“因子自身过去一年历史分位”，而不是未经转换的指标原值。每个因子先在 `[T-1个日历年,T]` 的自身有效指标序列内计算平均秩分位，再于 T 日跨因子计算该历史分位与未来收益的 Spearman；不做额外横截面 z-score，因为 Spearman 只使用截面排序，单调标准化不改变 IC。新增累计 IC 胜率历史序列，定义为截至 T 的有效原始日频 IC 中严格大于 0 的比例，IC=0 计为未胜；Web 放在左二轴并按百分数展示。

- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —
- **数据妥协事件**: 历史有，当前 v3 已关闭。r4 曾因旧池 score 不齐把终点由 2026-06-30 暂改为 2026-05-29；r5 不再设置统一固定终点，而是按每个因子×调仓频率动态推演。历史计划信号日没有 score 行或股票 score 整行为空时，不前填旧分数，也不解释为主动清仓，而是在当前调仓周期内逐交易日等待首个有效 score 截面，并继续遵守“信号后下一交易日收盘成交”；因子尾部停更只决定账户自然截止日。新池必须新开 round，不覆盖 r4。

本 SPEC 的边界：

- 本工具生成独立的因子—域—频率最高/最低分组候选账户，并基于全样本扣费后净值选择研究期多头方向；同时输出域指数基准、净超额 NAV、资格状态、周期 IC、因子间 Spearman 序列和统一指标注册视图。
- 本工具不定义因子选择权重、不汇总成最终股票组合、不宣称可交易超额。
- 动态配置器只保留注册接口，v1 不启用任何 allocator；不得在 construct 阶段自行补一个固定综合分。
- 指标动量择时研究是对既有 sleeve 的诊断性分档检验，不向股票层下单、不生成最终 allocator。它使用全样本选中多头方向，存在已声明的方向选择偏差，只能判断指标是否值得进入下一阶段严格 walk-forward 研究。

## 2. 策略逻辑

### 2.1 市场低效来源

AI 因子的有效性具有明显的时变性和域依赖性。同一因子可能在大盘、成长或某一行业中有效，在另一域中无效；同一表现指标也可能只在特定市场阶段或特定预测周期中有效。旧策略以单一固定动量口径跨期挑选因子，隐含“指标—未来收益关系稳定”的假设，样本外跟踪不支持该假设。

本工具不直接预测下一期赢家，而是把每个 AI 因子在每个域内实现为周频和月频两套可执行账户。每套账户先分别回测最高分组和最低分组，再用全样本扣费后累计净值确定研究方向，并同时观测多个时间周期和多个指标。该方向选择只用于第一阶段研究归因，不能直接当作未来可交易方向；后续动态策略研究必须重新做 walk-forward 方向判定。

### 2.2 为何可能持续

- 风格、行业与市值层面的资金迁移通常不是瞬时完成，域内因子收益可能存在短期持续性。
- 不同模型结构、训练目标和数据输入对市场状态的敏感度不同，AI 因子间可能存在可利用的表现异质性。
- 把绝对收益拆成域基准与域内超额，可减少市场 beta 对“因子正在生效”判断的污染。
- 多周期指标可以区分短期加速、趋势持续和中期回撤修复，避免把所有状态压缩成一个固定窗口。

### 2.3 何时失效

- AI 因子高度同质或共用训练样本，多个 sleeve 的表面分散可能只是重复暴露。
- score 为事后回填且缺少真实到达时间，历史回测可能使用实盘当时不可见的数据。
- 指标数量、周期数量和域数量扩大后，数据挖掘自由度显著增加；若后续直接挑历史最优组合，会重演固定指标过拟合。
- 周频/月频调仓的涨跌停、停牌递延、成交容量和滑点成本仍可能吞噬纸面多头收益。
- 某因子在特定域覆盖不足时，理论上精细的指标也不具可比性。

### 2.4 两阶段研究关系

| 阶段 | 项目 | 目标 | 输出边界 |
|---|---|---|---|
| 1 | `tool/ai_factor_domain_monitor` | 建立可注册的 factor→domain→parameter→metric 监控底座 | sleeve NAV、净超额、资格表、指标立方体 |
| 2 | `rotation/ai_factor_dynamic_momentum` | 研究指标对未来 sleeve 超额的 walk-forward 预测与组合配置 | 冻结后的 allocator + 可交易股票目标权重 |

阶段 2 至少依次验证：截面秩融合基线、基于近期样本外预测效力的自适应加权、市场状态门控。未经过 walk-forward 和 align，不得把任一方法写成 standard 策略。

## 3. 参数词汇表

### 3.1 注册架构

| 参数 | 单位 | 含义 | v1 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `factor_pool_registry` | 方法 | AI 因子池注册入口 | `current_internal_ai_v3` | 只返回 StateIndex standard factor code，不返回手写路径 | 用户确认 |
| `domain_registry` | 方法 | 域注册入口 | `broad_v1` | v1 支持 `matrix` / `union` 两类成员解析器 | 用户确认 |
| `parameter_registry` | 方法 | 分组、资格、调仓、成本参数入口 | `periodic_extreme_group_v3` | 参数集有唯一 ID，禁止调用方散落覆盖 | 用户确认 |
| `metric_registry` | 方法 | 指标注册入口 | `multi_horizon_v3` | 每项声明公式、输入类型、方向、最小样本与序列作用域 | 用户确认 |
| `allocator_registry` | 方法 | 动态配置器入口 | v1 为空 | 本项目禁止启用；阶段 2 才注册 | 用户确认两阶段拆分 |

所有注册器先落在本 research 的单文件 `strategy.py` 内，不修改 `quant_core`。只有跨研究范式稳定复用且经独立评审后，才允许提议下沉公共层。

### 3.2 AI 因子池与资格参数

| 参数 | 单位 | 含义 | v1 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `factor_pool_id` | — | 当前 A 股回测池快照 | `current_internal_ai_v3` | 29 个合法 registered internal AI 实体中的 28 个 A 股股票轴 code | 用户以下载包更新合法池 |
| `factor_lifecycle` | — | StateIndex 生命周期门 | `registered` | retired 一律不进入候选 | 用户确认 |
| `factor_score_policy` | — | score 日期可见性 | `exact_date_retry_next_trade_day_no_ffill` | 计划信号日无 score 行或股票整行为空时，在当前周期内逐交易日等待首个有效截面；不前填旧分数 | 用户于 2026-08-20 确认 A / 前视防御 |
| `factor_axis` | — | score 资产轴 | `CN_STOCK` | 列与当日域股票无有效交集时 inactive | 用户限定股票 AI 因子 |
| `cross_section_coverage_policy` | — | 因子当日域内覆盖率用途 | `diagnostic_only` | 仍输出有效 score 数/N，但不再作为资格硬门 | 用户于 2026-08-20 取消硬门 |
| `min_valid_score_policy` | — | top/bottom 可分离的最低有效分数条件 | `valid_score_count >= 2K` | `K=ceil(N/G)`；不足时两侧会重叠，故该数学条件仍是硬门 | 用户确认 1.A |
| `temporal_metric_validity` | — | 指标窗口的时间资格 | `full_window_active` | h 日窗口内任一日 inactive，则该 h 日指标为 NaN | 用户于 construct checkpoint 确认 |
| `pool_entry_policy` | — | 因子进入 | 不早于 2019-12-31 的首个实际因子分值日；首笔目标仍需股票轴、非恒定且 `valid_score_count>=2K` | runner 不生成因子尚未开始前的现金期或 inactive 行 | 用户于 2026-08-20 明确 |
| `pool_exit_policy` | — | 因子退出 | 任一必要资格条件失败即当日 inactive；覆盖率本身不触发退出 | 资格恢复后可重新进入 | 用户取消覆盖率硬门 |
| `score_standardization` | — | 域内 score 变换 | 当期 eligible 域内减均值后除以总体标准差 | 在分组与 IC 之前执行；标准差为 0 时 inactive | 用户明确要求域内重新标准化 |

`current_internal_ai_v3` 因子代码快照（顺序与 2026-08-18 下载包一致，剔除行业轴后共 28 个）：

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

`INTERNAL_AI_SCORES_CITIC1_HY_PUBLIC` 仍是 29 个合法 standard factor 之一，但其 30 列为中信一级行业而非股票，故不进入 `current_internal_ai_v3`、不生成股票候选账户。历史 v1/v2 注册快照与 r4 结果保持不可变。

### 3.3 域与分组参数

| 参数 | 单位 | 含义 | v1 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `domain_set` | — | v1 宽基域 | `csi300,csi500,csi1000,csi800,csi1800` | 均使用 PIT 成分 | 用户确认 |
| `group_policy` | — | 按域规模决定组数 | `adaptive_5_10_20` | N<100→5；100≤N≤1000→10；N>1000→20 | 用户原始需求 |
| `group_size_base` | — | 组数分母 N | 当日 domain eligible 股票数 | 在因子 NaN 过滤前确定，保证不同因子同域可比 | [历史经验] 覆盖率陷阱 |
| `candidate_sides` | — | 候选账户 | `top,bottom` | 两侧均为非负权重 long-only 股票账户，不做卖空 | 用户修正回测逻辑 |
| `candidate_count` | 只 | 每侧持仓数 | `ceil(N / group_count)` | top 取最高 K，bottom 取最低 K；并列按证券代码稳定打破 | 用户确认继续使用自适应分组 |
| `long_direction_selection` | — | 研究期多头方向 | 全样本扣费后期末净值较高侧 | top/bottom 相等时确定性选择 top；只用于研究展示 | 用户确认 1.A |
| `stock_weighting` | — | sleeve 内权重 | `equal_weight` | 每只目标股 1/有效目标数 | 用户确认 v1 口径 |
| `domain_index_benchmark` | — | 主比较基准 | 单指数域用官方指数；组合域用子域官方指数按上一交易日自由流通市值动态合成 | 禁止按域成员平均构造基准，也禁止对子指数固定平均 | 用户于 2026-08-17 修正 |
| `benchmark_weight_lag` | 交易日 | 组合域子指数规模权重滞后 | `1` | T 日组合指数收益只能使用 T-1 已知自由流通市值 | 前视防御 |

### 3.4 调仓、成本与指标参数

| 参数 | 单位 | 含义 | v1 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `rebalance_frequencies` | — | sleeve 信号频率 | `weekly,monthly` | 周末/月末均按交易日历取最后一个交易日 | 用户修正回测逻辑 |
| `universe_refresh` | — | 域成员刷新 | 每个信号日 | 使用信号日 PIT 截面，不使用当前最新成分回填 | 用户确认可扩展域 |
| `cash_rebalance` | — | 资金再平衡 | 与各自周/月执行日同步 | score 行缺失/整行为空只顺延信号，不清仓；其他内部资格失败的下一执行日清仓；停牌部分递延 | 用户修正回测逻辑 |
| `handle_bar_frequency` | — | rqalpha callback 频率 | `1d` | 当前 MatrixDataSource 支持 | 平台约束 |
| `execution_lag` | 交易日 | 信号到成交滞后 | `1` | T 信号→T+1 close | P13 / 用户确认 |
| `execution_price` | — | 撮合价格 | `close` | `matching_type=current_bar`，仅执行日下单 | P13 / 用户确认 |
| `start_date` | 日期 | 全局研究下界 | `2019-12-31` | runner 实际起点再按 `dynamic_factor_first_value` 向后解析，不得早于该日 | 用户明确要求 |
| `start_date_policy` | — | 回测起始解析 | `dynamic_factor_first_value` | `max(2019-12-31, factor_first_value_date)`；按 factor 解析，top/bottom 与各域共享 | 用户于 2026-08-20 明确 |
| `end_date_policy` | — | 回测结束日解析策略 | `dynamic_market_factor_watermark` | 按 factor×frequency 独立解析，不允许硬编码日常更新日期 | 用户确认动态水位 |
| `end_date` | 日期 | runner 实际回测结束 | 运行时动态解析（当前观测上界 `2026-08-17` 仅作审计锚点） | 不作为配置；必须等于推演结果 | 用户确认动态水位 |
| `initial_cash` | 元 | 单 sleeve 初始资金 | `100000000` | 所有 cell 相同 | [沿用系列值] `factor_momentum_tracking` |
| `metric_horizons` | 交易日 | 滚动指标周期 | `5,10,20,60,120` | 注册顺序固定，输出带 horizon | 用户原始需求 |
| `primary_return_basis` | — | 动量指标主口径 | `net_index_excess` | sleeve 净收益减域指数收益 | 用户于 2026-08-17 修正 |
| `aux_return_basis` | — | 辅助收益口径 | `sleeve_net,index_price` | 不直接进入阶段 2 目标 | 用户确认框架多维度 |
| `slippage_bps` | bp/边 | 滑点 | `5.0` | 与交易费率分开 | 用户于 construct checkpoint 确认 |
| `signal_abnormal_filter` | — | 信号日异常股票过滤 | `ST,suspended` | 稀疏标记缺失按正常；禁止状态前填 | 用户修正回测逻辑 |
| `suspension_defer` | — | 执行日停牌处理 | `retry_daily_latest_signal` | 可交易部分先执行；停牌部分逐日重试，新周期覆盖旧目标 | 用户修正回测逻辑 |
| `missing_signal_defer` | — | 计划信号日 score 缺失/整行为空 | `retry_daily_within_cycle_then_t_plus_1_close` | 当前周期内找到首个有效 score 日 D 后生成信号，D+1 close 成交；不得 D close 成交 | 用户确认 A |
| `ic_holding_interval` | — | IC 个股收益区间 | 本期执行日 close → 下期执行日 close | 末尾不完整周期不计 IC | 用户修正回测逻辑 |
| `backtest_update_policy` | — | 已有账户净值更新 | `exact_stateful_relay`；无合格状态快照时回退全区间重放 | 中继结果必须通过“全区间一次性回测 vs 分段中继”一致性门，禁止近似拼接 | 用户于 2026-08-18 明确要求 |

`cash_rebalance` 中的 inactive 清仓只适用于回测有效区间内部、已取得当期 score 后仍发生的必要资格失败，例如有效分数不足以分离两侧、资产轴错误或 score 常数。计划信号日没有 score 行或股票 score 整行为空属于调度延迟，不属于资格退出：不生成空目标、不清仓，在下一个计划信号到来前逐交易日等待首个有效 score 截面。覆盖率下降本身不再触发 inactive。因子文件到达自身尾部以后，不再人为生成新的 inactive 信号或清仓目标；账户在最后一个有效信号的持有周期末自然结束。

动态起始日与缺失信号顺延的确定性定义：

1. 全局研究下界 `base_start=2019-12-31`，factor 的实际首日为 standard raw score 日期轴中不早于该下界的首个日期；cell runner 起始日为两者较晚者，因子尚未开始前不生成 NAV、资格行或现金期。
2. 对每个计划周末/月末信号日 `T`，先读取 T 日精确 score。若 T 日没有行，或该 factor 的股票 score 整行均为空，则按交易日历逐日尝试 `T+1,T+2,...`，但搜索范围不跨越下一个同频计划信号日。
3. 找到首个有效 score 截面 `D` 后，域成员、ST、停牌过滤、标准化、分组与 IC 均使用 D 日截面；实际成交日为 D 后下一交易日 `E(D)` 的 close。D 日不得同日成交。
4. 若到下一个同频计划信号日前仍未找到有效 score，本周期不生成新目标，账户继续持有上一实际目标；下一个计划信号独立重新调度。该空缺周期的资格审计必须保留“未形成信号”的原因，但不得把它转成清仓目标或有效指标窗口。
5. 若计划信号已经处于 factor 尾部且在 cell 动态截止日前不可能形成 D+1 成交，则沿用动态截止日规则自然结束，不追加尾部空缺记录。

动态截止日的确定性定义：

1. `market_watermark(d)` 是 cell 所需股票行情、异常状态、域成员、域基准及组合基准权重矩阵的共同最新有效交易日；事件型分红/拆股表不参与日频水位取最小值。
2. `factor_dates(f)` 是 standard raw score 中实际存在的精确交易日集合；禁止前填，也不因文件晚于市场水位而外推市场行情。计划周期末缺行时允许按上文在周期内向后寻找有效截面 D。
3. 对频率 `q∈{weekly,monthly}`，在不晚于 `market_watermark(d)` 的交易日历中找到最后一个能在本周期内形成有效截面 D 且 D 后仍有下一交易日可成交的计划信号周期 `S(f,q)`。
4. 令 `next_period_end(S,q)` 为 `S` 后下一个交易周末/月末；cell 截止日为 `min(next_period_end(S,q), market_watermark(d))`。
5. 若因子已覆盖市场水位前最后一个可执行信号日，或者 score 水位超过市场水位，截止日直接由市场水位封顶。
6. top/bottom 两侧共享同一 factor×domain×frequency 截止日；不同 frequency 不强行对齐。

当前审计样例：`TRA_PUBLIC` 最后值为 2026-07-27，周频最后可用信号为 2026-07-24、月频最后可用信号为 2026-06-30，两者均自然结束于 2026-07-31；`DEEP_GRU` 最后值为 2026-08-13，周频最后可用信号为 2026-08-07，结束于 2026-08-14，而月频仍可使用 2026-07-31 信号并由市场水位封顶。

### 3.5 指标注册表 v3

设 `r_t` 为 sleeve 扣费后日收益，`b_t` 为域指数日收益，`e_t=r_t-b_t` 为主口径净超额，`NAV_e=∏(1+e_t)`。单指数域直接由官方指数 close 得到 `b_t`。组合域设子指数集合为 `K_d`，则 `w_{k,t-1}=FFMV_{k,t-1}/Σ_j FFMV_{j,t-1}`，`b_t=Σ_k w_{k,t-1}·(P_{k,t}/P_{k,t-1}-1)`；权重严格滞后一个交易日。指标只使用截至 T 的数据；任何未来 allocator 只能在 T+1 或更晚使用 T 的指标。

| metric_code | 输入 | 公式/语义 | 方向 | 最小样本 |
|---|---|---|---|---|
| `window_return` | `NAV_e` | `NAV_e[T]/NAV_e[T-h]-1` | 越高越好 | h |
| `sharpe` | `e_t` | `mean(e) / std(e) * sqrt(252)` | 越高越好 | max(5,h) |
| `calmar` | `NAV_e` | `((1+窗口累计收益)^(252/h)-1) / abs(窗口最大回撤)` | 越高越好 | h；5/10/20/60/120 全保留，回撤绝对值<1e-4 时 NaN，不截断大值 |
| `volatility` | `e_t` | `std(e)*sqrt(252)` | 越低越好 | 5 |
| `max_drawdown_abs` | `NAV_e` | 窗口最大回撤绝对值 | 越低越好 | 5 |
| `bias` | `NAV_e` | `NAV_e[T]/MA_h(NAV_e)[T]-1` | 双侧状态量，不预设越高越好 | h |
| `trend_slope_t` | `log(NAV_e)` | 窗口线性趋势斜率 t 值 | 越高越好 | 10 |
| `new_high_distance` | `NAV_e` | `NAV_e[T]/max_h(NAV_e)-1` | 越高越好 | h |
| `domain_ic` | 域内重新标准化 score + 调仓周期个股收益 | 每个完整持有期计算一次原始 Pearson IC；不按样本内保留方向翻转 | 越高越好 | 同一截面至少 3 个有效股票；下一执行日后才可用 |
| `peer_score_spearman_mean` | 同域各 AI 因子当日 score | T 日先对每个因子在当日 eligible 域内独立排名；目标因子与每个其他因子按共同有效股票计算 Spearman，再对有效 peer 等权平均，最后取过去 h 个交易日的均值 | 状态量，不预设越高越好 | 每对至少 3 个共同股票、至少 1 个有效 peer、滚动窗需 h 个有效日 |

`bias` 是状态量而非天然“越高越好”的评分项；阶段 2 必须通过 walk-forward 验证其方向，禁止在本项目中主观给正权重。

`domain_ic` 与 `peer_score_spearman_mean` 都属于统一 `metric_registry`：前者是调仓周期序列且无 h 维，后者与八个 NAV 指标一样具有 5/10/20/60/120 日维。Web 只提供一个指标选择器和一张指标图；选择 `domain_ic` 时显示单条 IC 序列，选择其他指标时按各自适用的 h 显示多条序列。

### 3.6 指标动量择时研究参数

| 参数 | 单位 | 含义 | 当前值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `timing_study_domains` | — | 参与指标择时研究的域 | `csi300,csi500,csi1000` | 不含 csi800、csi1800 | 用户指定 |
| `timing_study_frequencies` | — | 因子层调仓频率 | `weekly,monthly` | 两套研究独立计算，不混合样本 | 用户指定 |
| `timing_lookback` | 日历时间 | 当前指标的历史比较窗 | 过去 1 年，含当前日 | 必须已经具备完整一年的历史跨度；窗内仅使用当时已知有效值 | 用户指定“过去1年” |
| `timing_percentile_method` | — | 因子自身时间序列分位 | 窗内有效值 `rank(method="average", pct=True)` | 至少 4 个有效观测；不做因子横截面分位 | 确定性实现 |
| `timing_signal_bins` | — | 分位到信号映射 | `(0,25%]→0`、`(25%,50%]→1`、`(50%,75%]→2`、`(75%,100%]→3` | 边界归入较低一档；信号数值不按 metric direction 翻转 | 用户指定四分化 |
| `timing_signal_time` | — | 因子层信号时间 | 周末/月末最后交易日收盘 | 当日指标只能在下一交易日收盘后开始计收益 | P13 / 用户指定双频 |
| `timing_forward_return` | — | 信号检验标签/盯市收益 | 已完成区间为本次信号 T+1 close 到下次信号 T+1 close；最后未完成区间为本次信号 T+1 close 到最新可得 sleeve 净值日 | 使用 `excess_nav` 比值；收益只作诊断，不进入分位；未完成区间显式标记 | 前视防御 / 用户确认 |
| `timing_bucket_weighting` | — | 每档因子收益聚合 | 档内有效 AI 因子等权 | 不按指标值、因子波动或历史收益加权 | 用户要求简单回测 |
| `timing_bucket_missing_policy` | — | 当期档位无有效因子 | 该档独立空仓，周期收益记 0、净值保持不变、`factor_count=0` | 不截断其他有因子的档位，不用其他档收益填充 | 用户确认 |
| `timing_bucket_comparability` | — | 单调性统计共同样本门 | 持有区间完整且四档各至少 1 个有效因子 | 只约束单调性、胜率和分类；不约束四档净值独立延伸 | 用户确认 |
| `timing_latest_mark_policy` | — | 最后未完成持有区间 | 从本次执行日到所有相关 sleeve 可得的最晚共同净值日盯市，`period_complete=false` | 仅在最新日严格晚于执行日时生成；同日执行尚无持有收益，不写零长度重复点；不虚构下一调仓日，不纳入单调性、胜率或分类样本 | 用户确认 |
| `timing_extra_cost` | — | 因子层附加费率 | `0` | sleeve 已包含股票交易费率、滑点和递延成交；诊断分档不重复扣费 | 简单回测边界 |
| `timing_min_classification_periods` | 调仓期 | 是否给出稳定性分类的最低样本 | `12` | 少于 12 个四档可比完整区间标记 `insufficient` | 稳健性下限 |
| `timing_indicator_ic_frequency` | — | 指标 IC 截面频率 | 每个交易日 | 不只取周末/月末调仓日 | 用户明确要求日频 |
| `timing_indicator_ic_feature` | — | 指标 IC 自变量 | T 日因子自身过去一年指标历史分位 | 使用 `[T-1个日历年,T]` 内有效指标值的平均秩分位；完整一年跨度、至少 4 个有效观测；`domain_ic` 只使用 T 日收盘前已实现的最近一期值 | 用户确认与择时信号一致 |
| `timing_indicator_ic_standardization` | — | 分位后的横截面变换 | 不做额外标准化 | 历史分位已在 0～1 尺度；Spearman 再次排序，z-score 等单调变换不改变 IC | Spearman 秩不变性 |
| `timing_indicator_ic_forward_horizon` | 交易日 | 指标 IC 未来收益周期 | weekly→5、monthly→20 | T+1 close 为收益起点，退出日为其后第 5/20 个交易日 close | 用户明确指定 |
| `timing_indicator_ic_method` | — | 截面相关方法 | Spearman 平均秩 | 至少 3 个因子；指标或未来收益截面恒定时该日为 NaN | 确定性实现 |
| `timing_indicator_ic_cumulative` | — | 累计 IC | 原始日频 IC 逐日算术累加 | 不复利、不年化；均值为全区间有效原始 IC 算术均值 | 用户指定图形 |
| `timing_indicator_ic_cumulative_win_rate` | — | 累计 IC 胜率 | 截至 T 的有效原始日频 IC 中 `IC>0` 的比例 | IC=0 计为未胜；首个有效 IC 起输出 | 用户指定左二轴 |
| `timing_indicator_ic_aggregation` | — | 个性化聚合下的 IC | 同一信号日子研究有效 IC 等权 | 先算子研究 IC，再聚合；不向前填充 IC | 与现有子研究等权边界一致 |

适用组合总数必须从指标 scope 动态推导：八个 `daily_nav` 指标和 `peer_score_spearman_mean` 各研究 5/10/20/60/120 日，共 45 组；`domain_ic` 沿用原始周/月周期序列且不伪造 horizon，只研究 1 组。三个域 × 两个调仓频率 × 46 个指标—适用周期组合，共 276 套研究。

## 4. 信号定义 + 调仓

### 4.1 注册协议

v1 在单文件 `strategy.py` 内提供五个显式注册入口：

```python
factor_pools.register(pool_id, resolver)
domains.register(domain_code, membership_resolver, benchmark_spec)
parameter_sets.register(parameter_set_id, params)
metrics.register(metric_code, calculator, input_kind, direction, min_periods)
allocators.register(allocator_code, allocator)  # v1 保持为空
```

注册方法必须满足：

- 同一 code 重复注册立即报错，不允许后注册静默覆盖。
- 注册项均可序列化为快照，写入本轮结果以支持回放。
- resolver/calculator 为确定性纯计算；不得联网、不得读 raw、不得调用 LLM。
- 路径由 StateIndex 和 `quant_core.runtime.paths` 解析，注册项不保存 `.data` 的手写绝对路径。
- v1 只实现当前所需注册方法；未来风格、行业、概念域通过新增 resolver 扩展，不在现有分支硬编码。

### 4.2 v1 域定义

| domain_code | resolver | PIT 成员定义 | 主基准 |
|---|---|---|---|
| `csi300` | `matrix` | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | 沪深300 `000300.XSHG` |
| `csi500` | `matrix` | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | 中证500 `000905.XSHG` |
| `csi1000` | `matrix` | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | 中证1000 `000852.XSHG` |
| `csi800` | `union` | `csi300 ∪ csi500` | 中证800 `000906.XSHG` |
| `csi1800` | `union` | `csi300 ∪ csi500 ∪ csi1000` | `000906.XSHG` 与 `000852.XSHG` 按 T-1 自由流通市值动态合成 |

必须回归防御旧实现错误：历史 `factor_momentum_tracking` 曾把 `csi1800` 写成 `csi500 ∪ csi1000`，实际只有约 1500 股。本项目锚定 `csi1800 = 300∪500∪1000 = 800∪1000`，集合成员数与交集审计不通过时停止。组合域注册协议同时固定未来 `csi3800 = csi1800∪csi2000 = csi800∪csi1000∪csi2000`，但 `csi3800` 不属于当前 v1 active domain set。

### 4.3 周/月 sleeve 目标生成

分别对 weekly 和 monthly 调仓日历中的每个计划信号交易日 T、factor f、domain d：

1. 用 `MatrixAdapter.get_matrix(domain_member, T=T)` 取得 d 在 T 可见的 PIT 成员；union 域对同源 PIT 截面做集合并集。
2. 应用 ST 与停牌硬过滤，得到 `U_d(T)`，令 `N=|U_d(T)|`；稀疏异常标记缺失按正常处理，禁止使用会把历史 1 永久延续的状态前填。
3. 从 standard factor result 读取 f 在精确日期 T 的 score。若 T 行不存在或该 factor 股票 score 整行为空，则在不跨越下一同频计划信号日的前提下逐交易日寻找首个有效截面 D；后续所有截面处理使用 D。禁止把更早 score 前填到 T，也禁止用 D 的 score 在 D 日收盘成交。
4. 计算 `coverage = M/N`，其中 `M=count_non_null(score_f[T,U_d(T)])`。coverage 只落诊断字段，不与固定比例比较，不决定 active。
5. 组数：`G=5 if N<100 else 20 if N>1000 else 10`；令 `K=ceil(N/G)`。若资产轴不为股票、N=0，或在已找到 D 后仍有 `M<2K`，则 `(f,d,D)` 标为 inactive。计划日缺行/整行为空只触发调度顺延，不直接生成 inactive 清仓目标。`M>=2K` 是保证 top K 与 bottom K 不重叠的唯一数量硬门。
6. 在 `U_d(T)` 内只保留当日有效 score，并重新做当期标准化：`z=(score-mean(score))/std_population(score)`；标准差为 0 或非有限值时 inactive。该标准化同时供分组、IC 和当日因子间相关性使用。
7. 对标准化 score 降序排序；并列值先按证券代码升序稳定打破。top 账户取最高 K，bottom 账户取最低 K，各自只做非负等权 `w_i=1/K`。
8. 把实际信号日 D 的两侧目标映射到下一交易日 `E(D)`，只在 `E(D)` 的 close 执行。无顺延时 D=T；发生顺延时不得沿用原 T+1 执行日，也不得在 D 日 close 同日执行。
9. 只有 `E(D)` 落在该 factor×domain×frequency 的动态回测区间内才形成账户目标。若因子尾部没有覆盖新的周末/月末信号周期，不生成尾部 inactive 清仓；账户沿用最后一个有效目标到下一周末/月末，并在 `min(下一周期末, market_watermark)` 自然结束。

伪代码：

```python
for frequency in ("weekly", "monthly"):
  cell_end = infer_end_date(market_watermark, factor_dates, frequency)
  for T in signal_dates(frequency):
    if next_trade_date(T) > cell_end:
        continue
    for domain in domain_registry["broad_v1"]:
        universe = domain.members(T)                  # PIT, only <= T
        n = len(universe)
        groups = 5 if n < 100 else (20 if n > 1000 else 10)
        for factor in factor_pool_registry["current_internal_ai_v3"]:
            D = retry_within_cycle_until_factor_score_available(factor, T)
            if D is None:
                eligibility[T, factor, domain] = "deferred_signal_unresolved"
                continue  # 不写空目标，不触发清仓
            universe = domain.members(D)
            score = factor.score_exact(D).reindex(universe)
            k = math.ceil(n / groups)
            valid_score = score.dropna()
            if not factor.is_stock_axis(score) or len(valid_score) < 2 * k:
                eligibility[T, factor, domain] = "inactive"
                continue
            zscore = cross_section_zscore(valid_score)
            ranked = stable_rank(zscore, ascending=False)
            targets[next_trade_date(D), factor, domain, frequency, "top"] = equal_weight(ranked.head(k))
            targets[next_trade_date(D), factor, domain, frequency, "bottom"] = equal_weight(ranked.tail(k))
```

### 4.4 执行与收益口径

- `prepare()` 由注册快照生成当前 frequency/side 的 `execution_date → target_weights`，`handle_bar` 只消费冻结目标与待执行队列。
- 执行日先卖出不在最新目标中的可交易旧持仓，再买入最新目标中的可交易股票；`order_target_percent` 权重始终非负，不做空。
- 执行日停牌导致的未完成卖出/买入逐日重试。若新调仓周期到来，待执行目标立即替换为最新信号；旧持仓复牌时卖出后，只买入复牌日所处周期的最新目标。
- 可交易部分不等待停牌股票，先按计划执行；因旧停牌持仓占用资金导致未买足的最新目标，在旧持仓复牌卖出当日重新提交。
- 回测有效区间内部、已取得当期 score 后发生的 inactive cell 在下一执行日清仓，但对应现金期不作为有效 sleeve 表现；计划信号日 score 缺行/整行为空只顺延调度，不产生空目标。资格表为 inactive 或未形成信号的日期及未满足完整 h 日有效窗口的指标写 NaN。因子尾部水位之外不生成 inactive 行或清仓目标，避免把数据停更误解释为策略主动空仓。
- 同一 factor-domain-frequency 的 top 与 bottom 各用独立账户执行相同费率与约束；比较两者全样本扣费后期末净值，较高侧记为 `selected_long_side`。相等时选择 top。最终 `sleeve_nav.parquet` 只展示选中侧，两个候选账户的原始目录保留作审计。
- 不运行任何域 benchmark 策略账户；每个 factor-domain sleeve 直接绑定其域指数基准，主超额为 `sleeve net return − domain index return`。
- 300/500/1000/800 直接使用官方指数 close；1800 用800与1000官方指数收益按 T-1 自由流通市值动态合成。禁止按域成员平均构造基准，也禁止对子指数固定平均。
- bulk 参数循环由 skill/runner 编排；收益、成本、NAV、指标全部由确定性 runner 计算，LLM 只审阅结果。

### 4.5 IC、Spearman 与指标计算时序

对连续两个实际执行日 `E_i,E_{i+1}`，先按对应实际信号日 `D_i` 的 PIT 域成员、ST、停牌状态筛出 `U_d(D_i)`，再只用该域内有效 score 重新做 `ddof=0` 截面标准化；随后与个股 `close_adj[E_{i+1}]/close_adj[E_i]-1` 计算 Pearson 相关。该序列不按实际个股停牌递延调整，以保持同一截面统一持有期；末尾没有完整下一执行日的信号不计 IC。`domain_ic` 保留原始相关系数，不按全样本 top/bottom 保留方向翻转；该点最早在 `E_{i+1}` 收盘后可用。

对每个交易日 T 和域 d，先得到同一 `U_d(T)`。每个因子在该域内独立清理、标准化并使用平均秩处理并列；对目标因子 f 与池内每个 `g!=f`，按两者共同有效股票计算 Spearman，至少 3 个共同股票且两边秩均非恒定才有效。T 日目标因子的 `peer_mean(T)` 为所有有效 peer 相关系数的等权平均；没有有效 peer 时为 NaN。`peer_score_spearman_mean[T,h]` 再对过去 h 个交易日的 `peer_mean` 取算术均值，5/10/20/60/120 日窗口均要求 h 个有效日。该指标与 weekly/monthly 调仓频率无关，Web 在两种频率选择下展示同一日频结果。

当新 round 复用旧 round 中未受交易逻辑变化影响的账户时，聚合器必须统一资格表 schema：`valid_score_count=round(coverage×domain_size)`，`minimum_valid_score_count=2×ceil(domain_size/group_count)`；已有非空新字段必须与该投影一致，否则停止。复用资格行若仍含已废弃的 `coverage_below_threshold`，必须停止并要求补算对应账户，禁止在聚合阶段把 inactive 直接改成 active。该投影只补诊断列，不参与或改写账户交易结果。

T 日收盘后可用的净值指标只包含截至 T 已实现的 sleeve/benchmark 收益。全样本方向选择是研究期归因标签，存在样本内选择偏差；阶段 2 若使用方向或 `metric[T]` 形成 allocator 信号，必须在滚动训练窗内重新确定，最早只能在 T+1 收盘执行，并采用 purged walk-forward + embargo。

### 4.6 指标动量四档信号、单调性与日频指标 IC

对每个 `domain∈{csi300,csi500,csi1000}`、`frequency∈{weekly,monthly}`、已注册 `metric` 及其适用 `horizon` 独立计算：

1. 以该 frequency 的周末/月末最后交易日 T 为因子层信号日。对每个因子 f，取不晚于 T 的最新可用指标值；日频指标必须是 T 日值，`domain_ic` 取 `next_execution_date<=T` 的最新已实现 IC。
2. 在同一 `(f,domain,frequency,metric,horizon)` 的 `[T-1 calendar year,T]` 有效指标序列内计算当前值平均秩分位。只有该序列最早有效日不晚于 T-1 年且窗内至少 4 个有效值时才生成信号。
3. 分位按 SPEC.3.6 映射为信号 0～3。指标注册方向不参与映射：高波动率处于高分位仍标 3，后续由递增或递减单调性识别动量/反转关系。
4. 令 `E(T)` 为 T 后下一交易日。若存在下一同频信号，令 `E(T_next)` 为其下一交易日，因子完整未来标签为 `excess_nav_f[E(T_next)] / excess_nav_f[E(T)] - 1`，并标记 `period_complete=true`。最后一个尚无 `E(T_next)` 的区间以所有相关 sleeve 的最新共同净值日 L 为退出日；仅当 `L>E(T)` 时计算 `excess_nav_f[L] / excess_nav_f[E(T)] - 1` 并标记 `period_complete=false`。若 `L=E(T)`，说明信号刚在最新日收盘执行、尚无可观测持有收益，不写零长度重复退出点。区间内 sleeve 任一日 inactive 时，该因子不参与该档收益。
5. 对每个 signal 档位独立把当期有效因子收益等权平均。档内有因子时记录实际周期收益与因子数；没有有效因子时该档按现金处理，`bucket_return=0`、`factor_count=0`、`bucket_active=false`，其余档照常更新。禁止因某一档为空而跳过其他档，也禁止跨档填充收益。
6. 四档累计净值分别从 1 开始按各自完整时间轴连乘，因而都延伸到该研究频率可得的最晚退出日。只有 `period_complete=true` 且四档 `factor_count>0` 的退出日才计算 `monotonicity_rho=Spearman([0,1,2,3],[NAV_0,NAV_1,NAV_2,NAV_3])`，并记录 `NAV_0<=NAV_1<=NAV_2<=NAV_3` 与反向序列是否成立；空档现金期和最后未完成盯市期均不进入这些统计。
7. 至少 12 个四档齐全的完整周期后才分类：以最后一个可比完整周期的四档净值判断期末顺序，且超过半数历史可比退出日保持同向精确单调，标记 `stable_momentum`；期末非递增且超过半数日期保持反向精确单调，标记 `stable_reversal`；其他标记 `unstable`。不足 12 期标记 `insufficient`。摘要中的四档最终净值和最终日期来自已经独立延伸的最新盯市净值，分类终值秩相关来自最后一个可比完整周期，二者不得混用。

指标 IC 不复用上述周末/月末四档统计日期，而是另行按交易日 T 计算。对每个因子，先把 T 日指标转换为该因子在 `[T-1个日历年,T]` 内的平均秩历史分位；历史窗必须覆盖完整一年且至少有 4 个有效值。对 `domain_ic` 只向后查询 T 日收盘前已实现的最近一期值后再计算历史分位。不做额外横截面标准化，因为 Spearman 对 z-score 等单调变换不变。weekly 研究的未来标签为 sleeve `excess_nav` 从 T+1 close 到其后第 5 个交易日 close 的净超额，monthly 为第 20 个交易日；未来窗口内 sleeve 必须全程 active。每个 T 至少 3 个有效因子，历史分位和未来收益分别做平均秩后计算 Pearson，即 Spearman；任一截面恒定则该日无 IC。累计 IC 为有效原始日频 IC 按信号日排序后的算术累加；累计 IC 胜率为截至当日有效原始 IC 中严格大于 0 的比例；全区间 IC 均值为其算术均值。聚合多个维度时先计算子研究日频 IC，再对同一信号日的有效子研究等权，不做时间前填。

该回测只研究“指标状态是否能区分下一期 AI 因子 sleeve 表现”，不是把四档拼成一个可交易股票组合。`stable_reversal` 表示指标具有反向择时信息，不属于动量择时；只有 `stable_momentum` 可进入下一阶段动量候选池。

## 5. 数据合约

### 5.1 standard factor result

| 用途 | 实体来源 | 结果解析 | 状态 | 约束 |
|---|---|---|---|---|
| AI pool identity | StateIndex `factor_standard` | 29 个合法 registered 实体；v3 显式取其中 28 个股票轴 code | HIT | 包外 `INTERNAL_AI_*` 实体 retired；行业轴只留在 factor 域 |
| AI score | standard factor result 域 | `factor_result_root()` + StateIndex category/name → `score.parquet` | HIT | 只读 raw score，不消费 analysis/groups |
| 资格/时效 | score 日期与列轴 | exact-date + stock-axis + disjoint-extremes 数量门 | HIT | coverage 只诊断；不使用 raw，不使用 research 因子 |

29 个合法 score 已由 2026-08-18 交接包完成逐文件 SHA-256 校验并通过 standard pipeline 落库。28 个股票轴 score 的当前观测截止日在 2026-07-27～2026-08-17：`TRA_PUBLIC` 于 2026-07-27 截止，FactorVAE/HIST/FactorGCL 一组于 2026-07-31 截止，`DEEP_GRU` 于 2026-08-13 截止，`SCORES_V3_HQB` 于 2026-08-14 截止，其余可到 2026-08-17。这些日期仅用于本次数据审计；每次运行必须重新读取 standard score 日期轴和市场 matrix 水位，按 factor×frequency 推演实际终点。行业轴 score 截止 2026-07-03，仅作为被排除的 standard 实体保留。全部仍为 `incremental_ready=false` 的外部 seed-only 因子，未来更新继续依赖新的交接包，不能宣称自动持续生产。

### 5.2 域成员与交易日历

| 用途 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|
| 沪深300成员 | `ricequant_cn_eq_stock_universe_1d_index_000300_xshg_member` | HIT | 0/1 PIT，2000-01-04～2026-08-17 |
| 中证500成员 | `ricequant_cn_eq_stock_universe_1d_index_000905_xshg_member` | HIT | 0/1 PIT，2000-01-04～2026-08-17 |
| 中证1000成员 | `ricequant_cn_eq_stock_universe_1d_index_000852_xshg_member` | HIT | 0/1 PIT，2000-01-04～2026-08-17 |
| 中证800成员 | 上述 300、500 同日并集 | HIT（派生） | 2026-07-03 锚点=800，交集=0 |
| 中证1800成员 | 上述 300、500、1000 同日并集 | HIT（派生） | 2026-07-03 锚点=1800，三域两两交集=0 |
| 交易日历 | `ricequant_cn_all_market_trading_calendar_1d_is_open` | HIT | 1990-12-19～2026-12-31，1.0=开市 |

### 5.3 收益与 rqalpha 股票字段

| 用途 | rqalpha/计算字段 | matrix unique_name | 状态 | 元数据要点 |
|---|---|---|---|---|
| 研究收益复核 | `close_adj` | `ricequant_cn_eq_stock_quote_1d_close_adj` | HIT | `close×adj_factor` 后复权，至 2026-08-17 |
| 撮合 | `open` | `ricequant_cn_eq_stock_quote_1d_open` | HIT | 未复权，至 2026-08-17 |
| 撮合 | `high` | `ricequant_cn_eq_stock_quote_1d_high` | HIT | 未复权，至 2026-08-17 |
| 撮合 | `low` | `ricequant_cn_eq_stock_quote_1d_low` | HIT | 未复权，至 2026-08-17 |
| 撮合/NAV | `close` | `ricequant_cn_eq_stock_quote_1d_close` | HIT | 未复权，至 2026-08-17 |
| 撮合 | `volume` | `ricequant_cn_eq_stock_quote_1d_volume` | HIT | 日频成交量，至 2026-08-17 |
| 撮合 | `total_turnover` | `ricequant_cn_eq_stock_quote_1d_total_turnover` | HIT | 日频成交额，至 2026-08-17 |
| 撮合 | `prev_close` | `ricequant_cn_eq_stock_quote_1d_prev_close` | HIT | 未复权前收，至 2026-08-17 |
| 引擎复权 | `adj_factor` | `ricequant_cn_eq_stock_quote_1d_adj_factor` | HIT | 日频复权因子，至 2026-08-17 |

### 5.4 域指数主基准

| domain | benchmark | matrix unique_name | 状态 |
|---|---|---|---|
| csi300 | `000300.XSHG` | `ricequant_cn_eq_index_quote_1d_close` | HIT |
| csi500 | `000905.XSHG` | `ricequant_cn_eq_index_quote_1d_close` | HIT |
| csi1000 | `000852.XSHG` | `ricequant_cn_eq_index_quote_1d_close` | HIT |
| csi800 | `000906.XSHG` | `ricequant_cn_eq_index_quote_1d_close` | HIT |
| csi1800 | `000906.XSHG + 000852.XSHG` | close: `ricequant_cn_eq_index_quote_1d_close`；规模: `gild_cn_eq_index_valuation_1d_free_float_mv` | HIT；两项 matrix 均已在本地 class-base 管线更新至 2026-08-17 |

组合指数权重只使用 `gild_cn_eq_index_valuation_1d_free_float_mv` 的上一交易日值。GILD raw `LC_IndexDerivative.FreeFloatMV` 在 2020-01-02～2026-06-15 对 300/500/1000/800 均为 1561/1561 非空；不得用总市值、当日收盘后的规模或固定子指数权重替代。

### 5.5 数据缺口与后续域

| 域 | 当前状态 | v1 处置 |
|---|---|---|
| 上证50 | raw HIT / matrix MISS | 不启用；后续走 class-base matrix build |
| 中证A500 | raw HIT / matrix MISS | 不启用；发布前回溯段需单独标记 |
| 中证2000 | matrix PARTIAL | 不启用；现有 GILD matrix stale 且 2026-07-03 仅 1961 股，需同源重建+align |
| 中证3800 | 派生 PARTIAL | v1 不启用；定义固定为 `1800∪2000 = 800∪1000∪2000`，基准按三个官方子指数 T-1 自由流通市值动态合成；等待 2000 成分修复后启用 |
| 风格/行业/概念 | 未盘点 | 不在 v1；未来按用户 checkpoint 新增 resolver 和数据合约 |

## 6. 回测约束

**目标模式**: `realistic`

### 6.1 价格约束 (PriceLimitConfig)

- mode: `matrix`
- limit_up_field: `ricequant_cn_eq_stock_quote_1d_limit_up`
- limit_down_field: `ricequant_cn_eq_stock_quote_1d_limit_down`
- 偏差方向（off 时）: 日频高换手 sleeve 会假设涨停可买、跌停可卖，系统性高估可交易收益和低估尾部风险。

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)

- suspension.mode: `matrix`
- suspension.field: `ricequant_cn_eq_stock_quote_1d_suspended`；稀疏 1=停牌，缺失按非停牌处理。
- 信号过滤与执行重试都按日读取该稀疏标记，不得用 `load_state_panel` 向后延续历史停牌状态。
- 执行层使用 `retry_daily_latest_signal` 待执行队列，补足 rqalpha 当日拒单后不会自动跨日重试的行为。
- volume_limit_pct: `0.05`；单笔成交不超过当日市场量 5%，用户于 construct checkpoint 确认。
- slippage_bps: `5.0`；用户于 construct checkpoint 确认。
- 偏差方向（off 时）: 会明显高估小盘域的容量，尤其 csi1800。

### 6.3 universe 过滤 (STConfig + DelistConfig)

- st.mode: `matrix`
- st.field: `ricequant_cn_cs_st`；稀疏 1=ST，缺失填 0；信号过滤必须使用逐日 panel，禁止状态前填。
- delist.mode: `off`
- 偏差方向（delist off 时）: 当前只有在市状态而无独立 PIT 退市事件 matrix；指数 PIT 成分可降低但不能消除退市处理偏差，预期收益小幅高估。

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend.mode: `matrix`
- dividend.matrix_name: `ricequant_cn_eq_stock_dividend_event`
- split.mode: `matrix`
- split.matrix_name: `ricequant_cn_eq_stock_split_event`

> [历史经验] **[rqalpha_dividend_split_nav_bias]** — rqalpha 使用未复权 close 估值；关闭分红/送转事件会造成现金和股数不入账，历史案例年化低估 4.57pp。本项目必须开启两类事件，并用 close_adj 研究序列做抽样一致性校验。
> 来源: `rqalpha_dividend_split_nav_bias.md` | 类别: 失败经验（high）

### 6.5 交易费率

- 平台铁律：单边综合费率 `0.0015`，买卖对称、含印花税、纯比例，round-trip=`0.003`。
- 落地：`RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入。
- SPEC 不声明 `commission_multiplier`，不沿用旧 `factor_momentum_tracking` 的 rqalpha 乘数口径。

### 6.6 性能约束

> [历史经验] **[rqalpha_dividend_event_performance]** — 分红/送转事件若未按 order_book_id 预索引，会把日频多 cell 回测放大为 O(N) 扫描。construct smoke 必须抽查单 cell 运行时间，bulk 前先做 5 cell 性能门控。
> 来源: `rqalpha_dividend_event_performance.md` | 类别: 失败经验（high）

- `allow_constraint_trade_expansion=True`：仅用于 construct 门控。真实约束下，停牌/容量导致一次目标调整拆成跨日成交，成交记录数允许高于 optimistic；该放行不忽略空账户、NaN NAV 或零成交检查。

### 6.7 净值中继更新约束

2026-08-18 对当前 backtest 工具的审计结论为 **尚不满足精确中继**：`--skip-existing` 只跳过已有 `summary.json` 的账户，不恢复账户状态；`RQAlphaPlusRunner` 虽提供 `init_positions`，但通用 `StrategyRunner` 尚未传递期末现金与初始持仓，策略也未持久化 `latest_targets / pending_buys / pending_sells / has_target`。本地 r4 仅保留汇总及聚合结果，没有逐账户 `portfolio / positions / trades` 目录，不能据此无偏恢复期末账户。

启用 `exact_stateful_relay` 前必须补齐并验证以下契约：

1. 每个候选账户在旧截止日收盘后原子保存：可用现金、实际持仓数量、单位净值基数、最新目标、待卖集合、待买集合、是否已进入持仓期、最近信号/执行日、代码/注册池/参数/费率/数据哈希。
2. 新段从旧截止日的下一交易日继续，恢复上述状态；不得重复执行边界日调仓、费用、分红或拆股，也不得漏算跨边界首日收益。
3. 拼接使用账户价值和逐日收益连续关系，不把新段重新归一为 1 后冒充原净值；域指数与净超额序列使用同一边界。
4. 至少选择正常持仓、当期 inactive、存在停牌递延三类账户，在历史切分点同时跑“全区间一次完成”和“前段+中继后段”。交易、每日持仓和费用必须完全一致；净值与日收益仅允许浮点舍入误差。未通过时禁止批量中继。
5. 旧产物缺少合格状态快照时必须 fail closed：优先找回原逐账户产物；无法找回则从 2019-12-31 全区间重放，不得从目标权重或聚合 NAV 猜实际账户状态。

## 7. rqalpha 集成

### 7.1 Strategy 类骨架

```python
class Strategy(StrategyBase):
    strategy_code = "AI_FACTOR_DOMAIN_MONITOR_V1"
    tags = {
        "category": "tool",
        "horizon": "W/M",
        "asset": "stock",
        "turnover": "mid",
    }

    def prepare(self, context):
        # 从已冻结 registry snapshot 生成 execution_date -> target_weights。
        # 不读 raw，不调用 LLM，不在 handle_bar 计算滚动指标。
        ...

    def init(self, context):
        context.target_map = self._target_map

    def handle_bar(self, context, bar_dict):
        # 新执行日替换 latest target；未完成停牌委托逐交易日重试。
        # 先清退旧持仓，再设置非负等权目标。
        ...
```

### 7.2 handle_bar 频率

- frequency: `1d`
- `history_bars`: 否。全部目标在 `prepare()` 前视安全地生成，`handle_bar` 零指标计算。
- handle_tick: 不使用。

### 7.3 调仓时点

- 方案 B：`handle_bar` 内按预先生成的执行日 target map 自判，不启用 scheduler。
- 周末/月末计划日 T 正常有 score 时用 T 日截面；缺行或整行为空时在当前周期内顺延到首个有效日 D。两种情况都映射到实际信号日后的下一交易日；执行日的 `handle_bar` 用 `matching_type=current_bar` 收盘撮合。

> [历史经验] **[execution_timing_sensitivity]** — 短周期、高换手策略对执行价极度敏感；固定 T+1 close 是本研究核心合约，不允许在后续为改善结果切换成 T+1 open 或 T close。
> 来源: `execution_timing_sensitivity.md` | 类别: 失败经验

### 7.4 下单 API

- `order_target_percent`。
- 先对不在新目标的持仓下达 0 权重，再按目标等权下单。
- 目标权重均非负；不做空，不使用融资。

### 7.5 RQAlphaPlusRunner.run() 参数

```python
result = Strategy().run(
    start_date=resolved_factor_start_date,
    end_date=resolved_cell_end_date,
    initial_cash=100_000_000,
    benchmark="000300.XSHG",  # 主类 contract smoke；正式 cell 按 domain 声明主基准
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

context 自定义状态仅包括：`registry_snapshot_id`、`factor_code`、`domain_code`、`rebalance_frequency`、`candidate_side`、`target_map`、`latest_targets` 与待执行股票集合。指标立方体与 IC 由 run() 结果和注册的 metric calculator 离线派生，不在 `handle_bar` 中计算。

## 8. 策略集声明

本工具为参数化多策略集合。`current_internal_ai_v3` 的原始候选 cells 为 28 个股票轴 factor code × 5 个 domain code × 2 个调仓频率 × 2 个候选侧 = 560 个独立 long-only 账户。比较完成后得到 28×5×2=280 条研究期多头净值。候选数和保留序列数必须由注册池、域、频率与候选侧数量动态推导，不得写死。域指数是每个账户的基准时间序列，不是独立策略 cell；运行时不得把多个 cell 混在一个资金账户中。

| 类别 | 数量 | strategy_code 规则 | 用途 |
|---|---:|---|---|
| 主类 `Strategy` | 1 | `AI_FACTOR_DOMAIN_MONITOR_V1` | scaffold/contract smoke，不代表最终配置 |
| 候选账户 | 560 | `AIFDM_{DOMAIN}_{FACTOR_ALIAS}_{WEEKLY|MONTHLY}_{TOP|BOTTOM}_V3` | 独立可执行候选 NAV |
| 选中多头序列 | 280 | 不另建策略账户 | 聚合阶段按期末扣费净值选择并输出 |

`FACTOR_ALIAS` 从完整 factor code 确定性生成并写入 registry snapshot；若清洗后冲突，构建阶段直接报错，不添加随机后缀。

v1 固定维度：AI 池来源、下一交易日 close、候选账户股票等权、费率铁律、两侧互不重叠的最低数量门、域指数主基准、方向选择规则。coverage 是诊断量而非资格门。可变维度：factor pool resolver、domain resolver、benchmark spec、parameter set、metric set。allocator 在本项目中固定禁用。

## 9. 回测区间与预期

### 9.1 区间与资金

全局研究下界为 2019-12-31；实际起始时间由 `dynamic_factor_first_value` 按 factor 解析。结束时间由 `dynamic_market_factor_watermark` 在每次运行时按 cell 解析。

| 参数 | 值 | 说明 |
|---|---|---|
| `start_date` | 2019-12-31 | 用户指定的全局研究下界；不要求因子尚未开始的账户提前生成现金期 |
| 账户实际起始 | `dynamic_factor_first_value` | `max(base_start_date, factor_first_value_date)`；首个计划信号缺失时按周期内逐日重试规则生成首笔信号 |
| 样本结束 | `dynamic` | factor×domain×frequency 独立推演；当前市场水位观测值为 2026-08-17，但不是固定配置 |
| 初始资金 | 100000000 | 每个候选账户独立资金；该值保持无 Markdown 反引号以满足 runner 确定性解析 |
| benchmark | `000300.XSHG` | 主类 contract smoke；正式报告由每个 cell 的 domain benchmark spec 覆盖 |
| frequency | `1d` | 引擎逐日驱动；策略信号仅 weekly/monthly，下一交易日 close 执行 |

本工具不设“必须赚钱”的目标。区间收益、Sharpe、Calmar、波动率、最大回撤、乖离率、趋势斜率、距新高、域内 IC 与同域因子 Spearman 只作为 sleeve/score 状态与异常嗅探指标，不允许按全样本结果反向修改 v1 参数。

### 9.2 异常检测范围 [假设]

| 指标 | 合理审阅范围 | SUSPECT 触发 |
|---|---|---|
| Sharpe | -3～3 | abs(Sharpe)>4 |
| maxdd | -100%～0 | >0 或 <-95% 且无清盘记录 |
| Calmar | 不设固定幅度范围 | 非有限值或与公式重算不一致；短窗口极大有限值保留 |
| domain_ic | -1～1 | 超出相关系数边界或没有完整持有期仍有值 |
| peer_score_spearman_mean | -1～1 | 超出相关系数边界或窗口不足仍有值 |

阶段 2 的收益目标、最大回撤目标和 allocator 换手目标必须在独立 SPEC 中由用户确认，本项目不得代填。

### 9.3 中间验证锚点

| 锚点 | 预期 | 失败处置 |
|---|---|---|
| A1 v3 factor snapshot | StateIndex 29 个合法 registered；回测池 28 个股票轴 / 0 retired / 0 industry-axis | 停止，要求用户确认池变化 |
| A2 cell 数 | 560 candidate accounts；280 selected long series；0 benchmark strategy cell；数量由注册维度动态推导 | 停止，检查 registry 笛卡尔积及旧错误基准残留 |
| A3 2026-07-03 csi800 | `|300∪500|=800` 且交集=0 | 停止，域 align |
| A4 2026-07-03 csi1800 | `|300∪500∪1000|=1800` 且两两交集=0 | 停止，防旧 1500 口径回归 |
| A4b csi1800 基准 | 仅含 `000906.XSHG`、`000852.XSHG`；每日权重和=1且使用 T-1 `free_float_mv` | 停止，修组合指数时序/权重 |
| A5 组数边界 | N=99→5，N=100→10，N=1000→10，N=1001→20 | 停止，修 group policy |
| A6 权重 | top/bottom active 目标各自权重和=1；inactive=0 | 停止，修组合构建 |
| A7 时序 | 正常信号 T 或顺延信号 D 的首个持仓日均为各自下一交易日 close 后；D 日不得成交 | 停止，前视 bug |
| A8 成本 | 单边 0.0015；round-trip 0.003，另加 5bp/边滑点 | 停止，成本口径 bug |
| A9 NAV 一致性 | rqalpha 未复权+事件入账与 close_adj 抽样方向一致 | 差异超阈值则 align，不调策略参数 |
| A10 方向 | 每个 factor-domain-frequency 同时有 top/bottom；选中侧期末净值不低于另一侧 | 停止，修方向聚合 |
| A11 IC | 使用域内标准化 score 与本次执行 close→下次执行 close；末尾不完整周期排除 | 停止，修周期边界 |
| A12 停牌递延 | 新周期覆盖旧目标；复牌只执行当前最新目标 | 停止，修待执行队列 |
| A13 动态截止日 | 市场水位封顶；TRA周/月=2026-07-31，DEEP_GRU周=2026-08-14/月=市场水位，SCORES_V3_HQB周/月=市场水位 | 停止，修 factor×frequency 水位推演或 runner 日期覆盖 |
| A14 动态起点与缺失顺延 | 账户无因子开始日前现金期；已知5个历史缺失事件均在后续有效 score 日生成信号，并于再下一交易日 close 成交；不产生缺失日清仓 | 停止，修调度器并只补算受影响账户 |
| A15 日频指标 IC | 每日先计算因子自身过去一年指标历史分位且不做额外横截面标准化；weekly/monthly 分别使用 T+1 close 起未来 5/20 个交易日；原始 Spearman 在 [-1,1]，累计值等于原始日频 IC 逐日和，累计胜率等于截至当日 `IC>0` 的比例，尾部不完整窗口无 IC | 停止，修历史分位、日频截面、未来窗口、时点、累计值或胜率公式 |

### 9.4 研究产物

| 产物 | 落点 | 主键/内容 |
|---|---|---|
| 注册快照 | `rounds/r{N}/results/registry_snapshot.json` | factor/domain/parameter/metric/allocator 五类注册项 |
| 资格表 | `rounds/r{N}/results/eligibility.parquet` | date×factor×domain：状态、覆盖率、原因 |
| 方向选择 | `rounds/r{N}/results/direction_selection.parquet` | factor×domain×frequency：top/bottom 期末净值与 selected_long_side |
| sleeve NAV | `rounds/r{N}/results/sleeve_nav.parquet` | date×factor×domain×frequency：仅选中侧 net/index/excess NAV 与 active 状态 |
| sleeve 持仓 | `rounds/r{N}/results/sleeve_holdings.parquet` | execution_date×factor×domain×frequency×selected_side×symbol×weight |
| IC 序列 | `rounds/r{N}/results/ic_series.parquet` | signal/execution/next_execution×factor×domain×frequency：raw_ic、observations；不做方向翻转 |
| 因子相关性指标 | `rounds/r{N}/results/score_spearman.parquet` | date×factor×domain×horizon：与池内其他因子的 Spearman 相关性均值 |
| 指标立方体 | `rounds/r{N}/results/metric_cube.parquet` | date×factor×domain×horizon×metric×return_basis |
| 数据审计摘要 | `rounds/r{N}/results/data_coverage.json` | 因子起止、inactive 原因、域覆盖 |
| 指标择时信号 | `rounds/r{N}/results/momentum_timing/signals.parquet` | signal/entry/exit×factor×domain×frequency×metric×horizon：指标值、过去一年分位、0～3 信号、下一期或末段盯市净超额标签、`period_complete` |
| 指标择时分档净值 | `rounds/r{N}/results/momentum_timing/bucket_nav.parquet` | exit_date×domain×frequency×metric×horizon×signal：档内因子数、周期收益、累计净值、`bucket_active`、`period_complete`；空档按现金保留该期行 |
| 历史单调序列 | `rounds/r{N}/results/momentum_timing/monotonicity.parquet` | exit_date×研究组合：四档累计净值 Spearman、递增/递减精确单调状态 |
| 日频指标 IC | `rounds/r{N}/results/momentum_timing/indicator_ic.parquet` | signal_date×研究组合：因子自身过去一年指标历史分位与未来 5/20 日 sleeve 净超额的原始 Spearman、累计 IC、累计 IC 胜率、截面因子数、entry/exit 日期 |
| 指标择时摘要 | `rounds/r{N}/results/momentum_timing/summary.parquet` | 276 套组合的样本数、四档期末净值、稳定比例、动量/反转/不稳定分类 |
| 指标择时谱系 | `rounds/r{N}/results/momentum_timing/manifest.json` | 方法参数、源产物 SHA-256、行数、日期覆盖与分类计数 |
| 标准回测产物 | `rounds/r{N}/strategies/{STRATEGY_CODE}/` | RQAlphaPlusRunner nav/trades/positions/summary + 资格/持仓/截面诊断 |

## 10. 前视偏差清单

- [ ] **AI 池事后选择**: 当前 v3 用 2026-08-18 下载包确认的 28 个股票轴因子回测 2020～2026，池构成本身含存活者偏差；结果只能用于方法研究，不能宣称真实历史可交易。
- [ ] **score 回填与训练重叠**: external score 缺真实到达时间，模型训练样本可能覆盖回测期；exact-date 只能防止策略层前填，不能修复上游回填偏差。
- [ ] **动态退出只看当时文件日期**: T 日 eligibility 只读取 score 的 T 截面；不得根据 2026 年最终停更日期回溯剔除历史活跃期。
- [ ] **域成员 PIT**: 所有成员使用 `MatrixAdapter.get_matrix(..., T=T)`；union 只并 T 截面，不得使用当前成分回填历史。
- [ ] **旧 1800 口径回归**: csi1800 必须为 300∪500∪1000=800∪1000；不得复用旧代码中的 500∪1000。
- [ ] **组合指数权重**: csi1800/未来 csi3800 只能使用各子指数 T-1 自由流通市值；禁止成员平均、子指数固定平均或 T 日收盘后权重。
- [ ] **域内标准化**: score 只能在当期信号日完成域成分、ST、停牌过滤后做截面标准化；不得使用全市场或未来样本均值/标准差。
- [ ] **候选方向**: top/bottom 都是 long-only 候选账户；不得把 bottom 写成卖空收益。全样本选择仅用于研究展示，未来策略必须 walk-forward 重估方向。
- [ ] **覆盖率诊断时序**: coverage 只用 T 日因子值和 T 日域成员；不能用未来完整样本覆盖率决定 T 日状态，且不得恢复固定覆盖率硬门。
- [ ] **下一交易日 close**: 周末/月末计划日正常信号 T 或缺失后顺延信号 D 生成的目标，都只能在各自下一交易日收盘执行；禁止信号日成交或下一交易日 open 替代。
- [ ] **停牌递延**: 待执行目标必须被新周期最新信号覆盖；禁止复牌后买入已经过期的旧目标。
- [ ] **IC 区间**: IC 使用计划执行日 close 到下次计划执行日 close；不得误用信号日 close 或当日到次日收益。
- [ ] **指标滚动窗口**: metric[T,h] 只用截至 T 的已实现收益；`shift(-h)` 只能生成训练标签，不能进入特征。
- [ ] **完整活跃窗口**: h 日内含 inactive 日期时指标为 NaN，禁止把现金期 0 收益解释为低波或高 Sharpe。
- [ ] **域重叠**: 300/800/1800 高度嵌套；本工具只独立观察，阶段 2 聚合前必须处理重复股票和重复风险预算。
- [ ] **多重检验**: 5 域×28 因子×5 周期×多指标会产生大量比较；阶段 2 必须 purged walk-forward + embargo，并保留未触碰的样本外区间。
- [ ] **成本与公司行动**: 候选账户必须使用 flat-rate 费率、滑点、涨跌停、停牌、ST、分红和拆股约束；关闭任一约束需新用户 checkpoint。
- [ ] **外部 score 水位**: 每个 factor×frequency 独立推演起止日，不能前填，也不能用最早开始/停止的因子截断其他账户。因子开始前不得生成现金期；因子尾部停更后不得追加 inactive 清仓/现金期；历史计划信号日缺行/整行为空时必须在当前周期内逐交易日重试，并保持 D+1 close。29 个因子仍为 seed-only，未来每次交接都必须重新读取实际日期轴，不能假设自动持续生产。
- [ ] **allocator 禁用**: v1 不得从 metric cube 自动选赢家或生成总组合；任何 allocator 都需独立 SPEC 和前视审计。
- [ ] **指标时间序列分位**: 每个因子只和自己过去一年当时已知的指标历史比较；禁止把当日 28 因子横截面排名冒充时间序列分位，也禁止使用 T 之后的全年样本确定 T 的分位。
- [ ] **因子层收益标签**: T 日指标信号只能对应 E(T) close 至 E(T_next) close 的未来净超额；禁止包含 T→E(T) 的不可交易收益，禁止用同期收益回填信号。
- [ ] **IC 可见时间**: `domain_ic` 只有在对应 `next_execution_date` 收盘后才可用；周/月信号只能取当时已经完成的上一段 IC，不能使用尚未结束的本段 IC。
- [ ] **分档独立延伸**: 任一信号档为空只把该档当期记为现金并保持净值，其他档继续按实际因子收益更新；禁止因空档截断全部序列或用其他档收益填充。四档最新净值可以来自独立活跃样本，不能直接当成单调性统计样本。
- [ ] **末段盯市与共同统计样本**: 最后无下一执行日的持有区间只能按最新可得 sleeve 净值盯市并标记未完成，不能虚构下一调仓收益；单调性、胜率和分类只使用持有期完整且四档均有因子的退出日。
- [ ] **日频指标 IC 时点**: T 日指标只能对应 T+1 close 起的未来 5/20 个交易日 sleeve 净超额；尾部窗口不完整或区间内 inactive 时不得产生 IC，禁止把 T close 同日成交收益、离散档位或四档累计净值代入。
- [ ] **日频指标 IC 历史分位**: 每个因子只用 `[T-1个日历年,T]` 内当时已知的自身指标历史计算平均秩分位；禁止使用 T 后数据、当日全因子原值直接计算 IC，或把横截面 z-score 当成必需步骤。
- [ ] **指标 IC 聚合**: 任意维度聚合先得到各子研究日频 IC，再对同一信号日有效 IC 等权；禁止前填 IC 或把不同日期拼成同一截面。
- [ ] **方向解释**: 信号值始终表示指标历史分位从低到高，不按指标“越高/越低越好”预先翻转；递增定义为动量，递减定义为反转，避免把反转关系包装成动量能力。
- [ ] **双重样本选择**: 当前择时研究使用 r6 全样本选出的 sleeve 多头方向，择时结果仍含方向选择偏差；不得据此直接注册 allocator，下一阶段必须在训练窗内重新选择方向并做 purged walk-forward。

## 历史经验

| 标签 | 类别 | 注入位置 | 处置 |
|---|---|---|---|
| `structural_model_coverage_trap` | 失败（high） | SPEC.3.2 / 3.3 / 4.3 | 部分采纳：coverage 与有效数量继续显式审计、组数分母不随因子缺失变化；用户明确取消 85% 硬门，改为只要求 top/bottom 不重叠 |
| `rqalpha_dividend_split_nav_bias` | 失败（high） | SPEC.6.4 | 采纳：分红/拆股 matrix 强制开启，close_adj 做抽样对照 |
| `rqalpha_dividend_event_performance` | 失败（high） | SPEC.6.6 | 采纳：bulk 前做 5 cell 性能门控 |
| `execution_timing_sensitivity` | 失败 | SPEC.7.3 / SPEC.10 | 采纳：T+1 close 固定为核心合约 |
| `rqalpha_commission_multiplier_calc` | 理论 | SPEC.6.5 | 当前 P13 已取代旧乘数换算；使用 flat-rate，不引用 multiplier |

检索记录：使用 `ExperienceRetriever(pipeline="auto-strategy-replicate", phase="spec")` 两次检索 AI 因子动量、覆盖率、日频调仓、成本、T+1 与公司行动；人工过滤财务字段等弱匹配后注入 5 条。

## 版本记录

- `0.13.0`（2026-08-26）：按用户确认把日频指标 IC 的自变量由连续指标原值修正为与择时信号一致的“因子自身过去一年指标历史分位”。历史窗含 T 日、必须覆盖完整一个日历年且至少 4 个有效值；分位后不做额外横截面标准化，因为 Spearman 对单调变换不变。新增累计 IC 胜率序列，定义为截至当日有效原始 IC 中 `IC>0` 的比例，IC=0 计为未胜；Web 使用左二轴按百分数展示。r6 增量落盘 360,217 条、276 个研究组合，信号日期覆盖 2021-01-07～2026-08-07；累计 IC 最大复算误差约 `1.42e-13`，累计胜率误差为 0，各研究全区间平均 IC 为 -8.80%～8.46%。
- `0.12.0`（2026-08-26）：按用户要求把动量研究详情的“历史单调性稳定度”图替换为日频指标 IC。每个交易日以因子为截面计算连续指标原值与未来 sleeve 净超额的平均秩 Spearman；周频研究使用 T+1 close 起的未来 5 个交易日，月频使用未来 20 个交易日，未来窗口必须完整且全程 active。新增原始日频 IC、累计 IC（逐日算术和）与全区间均值；个性化聚合按同一信号日对子研究 IC 等权且不前填。r6 增量落盘 427,628 条、276 个研究组合，信号日期覆盖 2020-01-07～2026-08-07；Web 将原始日频 IC 显示为向后 5 个有效交易日简单移动平均并在右轴按百分数展示，在图例中显示全区间原始 IC 均值，累计 IC 左轴保留普通数值。原四档净值、单调性产物和分类字段继续保留。
- `0.11.0`（2026-08-24）：按用户确认取消择时净值的因子/四档完整性截断。四个信号档独立累计，当期无有效因子的档位按现金保持净值并记录 `factor_count=0`；最后未完成持有区间按最新 sleeve 净值盯市并显式标记，最新日等于执行日时不写尚无持有收益的零长度重复点。单调性、胜率和分类仍只使用四档齐全且持有期完整的日期；Web 个性化聚合终点改为最长子序列，较短子序列后续按现金延续。
- `0.10.1`（2026-08-23）：按用户修正把指标动量择时研究的第三域由中证800替换为中证1000；研究域固定为沪深300、中证500、中证1000，因子档内聚合与其余研究参数不变，组合总数仍为 276。底层 `broad_v1` 多域监控继续保留中证800。
- `0.10.0`（2026-08-23）：新增沪深300、中证500、中证800上的指标动量四档研究。每个因子在周末/月末信号日按自身过去一年指标时间序列分位生成 0～3 信号，以下一调仓区间 sleeve 净超额做四档等权简单回测；新增历史单调 Spearman、精确单调稳定率和 `stable_momentum/stable_reversal/unstable/insufficient` 分类，并要求 Web 在“多维结果”后增加独立“动量研究”菜单页。域内 IC 沿用原始周期序列，不伪造多 horizon。
- `0.9.0`（2026-08-20）：按用户确认 A 新增 `dynamic_factor_first_value` 起点与 `retry_daily_within_cycle_then_t_plus_1_close` 缺失信号调度。账户不再从早于因子首日的 2019-12-31 生成现金期；计划周/月末缺 score 行或股票整行为空时，在当前周期内逐交易日等待首个有效 score 日 D，并严格于 D+1 close 成交，不前填分值、不生成缺失日清仓目标。
- `0.8.1`（2026-08-20）：明确覆盖率口径变更的账户级增量边界；未受影响账户复用历史净值，受影响 top/bottom 单元重算。聚合阶段对复用资格表补齐 v3 的有效分数数目与最低可分离数目诊断列，并对既有新字段做一致性校验；禁止借 schema 迁移改写 active 状态或账户 NAV。
- `0.8.0`（2026-08-20）：取消 85% 覆盖率硬门，coverage 改为诊断字段，资格数量门改为 `valid_score_count>=2K`。技术指标收敛为八个 NAV 指标 + 原始域内 IC + 同域 peer score Spearman 均值；IC 在域过滤后重新标准化，IC 与 Spearman 统一进入 Web 指标选择器。卡玛保留全部五个窗口的标准年化结果，不截断短窗口大值。
- `0.7.0`（2026-08-18）：撤销统一固定终点与“尾部缺分数后inactive清仓”口径。新增 `dynamic_market_factor_watermark`：市场依赖共同水位封顶，按 factor×frequency 找最后可用周末/月末信号，并把既有持仓延续到下一周期末。当前锚点 TRA 周/月截止 2026-07-31，DEEP_GRU 周频截止 2026-08-14、月频到市场水位；日常更新不再修改 SPEC 日期。
- `0.6.1`（2026-08-18）：用户再次确认 r5 的“最新日期”为 2026-08-17。全局交易日历、行情、域成分、基准和 NAV 统一跑到该日；撤销以 28 因子共同水位 2026-07-27 截断全局回测的错误解释，单因子尾部缺 score 改按既有 exact-date 规则进入 inactive。
- `0.6.0`（2026-08-18）：响应用户“2020 年至今完整回测并更新 Web”，将“至今”锁定为 28 个股票轴因子的共同最新精确日期 2026-07-27；确认 2026-07-24 最新周末信号全覆盖，要求新 round 从 2019-12-31 信号日起全区间重放并重新统计 560 个候选账户、280 条选中多头序列。
- `0.5.0`（2026-08-18）：以下载包冻结 29 个合法 internal AI standard 实体；注册 `current_internal_ai_v3`，股票回测池为剔除中信行业轴后的 28 因子，候选账户/保留多头序列改为 560/280。旧包外实体 retired，恢复原定 2026-06-30 回测终点；v1/v2 与 r4 保持不可变，新池待新 round 回测。
- `0.4.0`（2026-08-18）：从股票回测池剔除行业资产轴 `INTERNAL_AI_SCORES_CITIC1_HY_PUBLIC`，注册 `current_internal_ai_v2` 过渡快照；当前规模改为 30 因子、600 个候选账户、300 条保留多头序列，并要求所有数量由注册维度动态推导。新增精确状态中继契约；当前工具审计不满足中继，历史 r4 不回写。
- `0.3.0`（2026-08-17）：改为 2019-12-31 起的周末/月末双频回测；每个周期同时回测 top/bottom long-only 账户，以全样本扣费后净值选研究期多头方向；新增域内 score 标准化、周期 IC/ICmean/IC胜率与停牌递延最新信号规则。因外部 score 未补齐，终点由原 2026-06-30 暂改 2026-05-29并标记数据妥协。
- `0.2.0`（2026-08-17）：域基准统一为官方宽基指数或官方子指数合成，不注册 benchmark cell；csi1800 定义为800+1000按 T-1 自由流通市值动态合成，并冻结未来 csi3800 的同类定义。
- `0.1.0`（2026-08-16）：首版可注册 AI 因子多域监控框架。
