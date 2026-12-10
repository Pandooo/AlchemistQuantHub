# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: full
> 审计模式: 标准审计
> Round: r1
> SPEC 版本: 0.1.0
> 原始来源: TEAM行业轮动策略：四主体行为解构与信号合成 (天风证券)

## §0 概览

本轮 construct/backtest 机械产物通过, 但 strict replication 锚点未通过。MA/EMA 参数选择符合用户授权: 仅使用原文 p36 中间指标截面排名搜索, 未使用年化收益、Sharpe、回撤等终态绩效调参。

| 项 | 数 |
|---|---:|
| 手工终态锚点总数 | 9 |
| 手工中间/诊断锚点总数 | 7 |
| within | 1 |
| below / worse | 7 |
| flag | 2 |
| unmatched | 6 |

| 优先级 | 项 |
|---|---:|
| [高] | 2 |
| [中] | 2 |
| [低/慎重] | 1 |

结论: 本轮不进入 `/auto-strategy-replicate:standard`, 需回到 construct/data 迭代后重新 backtest + align。

## §3 结果差距审查

### §3.1 锚点对齐

自动脚本 `spec_diff.py --round r1` 未能将 SPEC.9 的手工锚点映射到标准 metric, 三个策略均返回 13 个 intermediate unmatched。因此本节以 `_summary.csv`、各策略 `statistic_all.csv`、`nav.csv` 和 construct log 手工对账。

#### §3.1.1 终态指标锚点

| 锚点 | 原文值 | 本轮实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| A4 策略一年化收益 | 17.03% | 10.07% | -6.96pp | below |
| A5 策略一年化超额 | 8.75% | 2.24% | -6.51pp | below |
| A6 策略一超额最大回撤 | -20.72% | -31.56% | 回撤更深 10.84pp | below/worse |
| A7 策略二年化收益 | 18.05% | 11.90% | -6.15pp | below |
| A8 策略二年化超额 | 9.77% | 4.07% | -5.70pp | below |
| A9 策略二信息比率 | 1.19 | 未产出 | - | unmatched |
| A10 策略三持有 3 行业多头年化超额 | 9.81% | -4.33% | 方向相反 | flag |
| A11 策略三持有 3 行业多空年化收益 | 13.75% | 未产出 | - | unmatched |
| A12 策略三 2023 以来多空年化收益 | 16.34% | 未产出 | - | unmatched |

说明:
- 年化收益来自 `rounds/r1/strategies/_summary.csv`。
- 年化超额为 align 诊断计算: Gild 30 个中信一级行业指数等权基准年化收益与策略年化收益之差, 不回写 backtest 产物。
- 策略三当前产物是 long-only top3 行业组合, 没有 short leg 和分段 long-short 诊断。

#### §3.1.2 中间产物锚点

| 锚点 | 原文值 | 本轮实际 | 判定 |
|---|---|---|---|
| A1 趋势单因子多空年化超额 | 9.43% | 未产出单因子 long-short 诊断 | unmatched |
| A2 拥挤度单因子多空年化超额 | 4.11% | 未产出单因子 long-short 诊断 | unmatched |
| A3 趋势+拥挤二因子多空年化超额 | 11.82% | 未产出二因子 long-short 诊断 | unmatched |
| A13 p36 财报景气排名 | 0-28 截面排名 | MAE 7.6071, Spearman 0.3231 | flag |
| A13 p36 分析师景气指数排名 | 0-28 截面排名 | MAE 2.7143, Spearman 0.9130 | within |
| A13 p36 分析师 zscore 排名 | 0-28 截面排名 | MAE 5.2143, Spearman 0.6563 | below |
| A13 p36 综合景气排名 | 0-28 截面排名 | MAE 6.0000, Spearman 0.5140 | below |

MA/EMA 搜索结果:
- `financial_ema_span = 15`
- `analyst_ma_window = 7`
- 搜索目标为 p36 最新中间指标排名 MAE, 未使用终态绩效。

### §3.2 数据合约复审

| 检查项 | SPEC 数据源 | 原文数据源 | 口径差异 | 偏差影响方向 | 判定 |
|---|---|---|---|---|---|
| 行业指数行情 | Gild 中信一级行业指数 `CI005001`-`CI005030` | Wind/报告展示口径 | 执行载体可比, 但行业数量与历史覆盖可能有差异, `CI005030` 2017 前不可交易 | 对早期组合和基准有影响 | 数据可解释 |
| 拥挤度换手 | RiceQuant 个股近月换手率按 PIT 行业聚合 | 原文行业换手率/成交额口径 | 股票层聚合替代行业直接口径 | 方向不确定, 影响策略一/二筛选 | 需复核 |
| 财报景气 | RiceQuant PIT 财报/快报/预告行业月末矩阵 | 原文财务数据源未披露, 报告通常 Wind 口径 | 单季度、快报/预告覆盖、MAD/EMA/边际变化实现可能不完全一致 | 与 A13 财报 Spearman 低一致 | 高嫌疑 |
| 分析师景气 | GoGoal p14 base + MA7 | 原文分析师预测数据 | 顶层公式一致; `weight_i` 乘法组合和准确性字段为 GoGoal 可得近似 | p36 分析师主指标对齐好, zscore/综合仍受影响 | 部分可解释 |
| 基金 T 因子 | Gild 基金持仓 + negotiablemv + 主动权益 snapshot | Wind 流通市值 + 主动权益基金样本 | 基金样本、流通市值、披露链和 top10 重仓口径可能差异较大 | 与策略三超额方向相反一致 | 高嫌疑 |

数据层结论: 策略一/二主要偏差来自财报景气与拥挤度口径; 策略三主要偏差来自基金 T 因子供应商/样本口径和评价产物缺失。

### §3.3 显性信息对比

| SPEC 环节 | SPEC 描述 | 原文描述 | 等价性 | 影响 |
|---|---|---|---|---|
| 趋势 | 52 周线性加权超额 IR | p4 同口径 | 基本等价 | 低 |
| 拥挤度 | 换手、波动、beta 比率 6 年 zscore 等权 | p6 同框架 | 公式框架等价, 换手字段非完全等价 | 中 |
| 财报景气 | ROE/净利/营收基础矩阵 EMA15 后一月差分和排名 | p10 MAD 去极值、EMA、4 周边际变化 | 框架等价, 参数和供应商未披露 | 高 |
| 分析师扩散 | `Σ(signal_i*weight_i)/Σweight_i`, MA7 | p14 顶层公式一致, MA 未披露 | 顶层等价, 权重细节近似 | 中 |
| 综合景气 | 20/20/30/30 | p15 同权重 | 等价 | 低 |
| 策略一规则 | 趋势拥挤二维 top5 后剔除财报最差 5 | p11 同规则 | 等价 | 低 |
| 策略二规则 | 景气 top60%, 趋势 top10, 剔除拥挤 top30%, 补足 6 | p16 同规则 | 等价 | 低 |
| 策略三规则 | top3 long-only | p25 long top3, p25-p26 另给 long-short 诊断 | 组合等价, 评价诊断缺 short leg | 高 |

### §3.4 隐含信息对比

| 隐含决策 | 来源 | 当前假设 | 判定 |
|---|---|---|---|
| EMA15/MA7 | 用户确认 + p36 搜索 | 用中间排名锚点定参, 不用终态绩效 | 合理 |
| `weight_i=coverage_ratio*star_rating_1ym/5` | 原文未披露组合细节 | 覆盖比例与预测准确性乘法映射 | 存疑但可审计 |
| 行业等权基准 | SPEC/报告文字 | Gild 30 行业动态可用列等权 | 合理但需产出正式 benchmark artifact |
| 手续费/slippage | 原文未披露 | rqalpha 默认佣金倍率 1, 滑点 0 | 合理但影响报告收益对齐 |

### §3.5 构建代码偏差判定

| 代码位置 | 关联子节 | 代码实现 | 偏差类型 |
|---|---|---|---|
| `exploration/strategy.py:83` | prepare | MatrixAdapter 预加载, handle_bar 不直接读矩阵 | 合规 |
| `exploration/strategy.py:211` | 财报景气 | EMA15 + diff(1) + 截面排名 | `[FACTOR_SPEC]`, 与原文可见框架一致但中间锚点弱 |
| `exploration/strategy.py:232` | 综合景气 | GoGoal MA7 扩散 + MA7 ROE_FTTM + 12 月 zscore | `[FACTOR_SPEC]`, 分析师主指标强, zscore/综合中等 |
| `exploration/strategy.py:297` | 策略一 | 月首触发, 使用严格早于 `context.now` 的上一截面 | 无实现 bug |
| `exploration/strategy.py:332` | 策略二 | 月首触发, 规则顺序与 SPEC 一致 | 无实现 bug |
| `exploration/strategy.py:383` | 策略三 | 信号变化即调仓 top3 long-only | `[EXEC_CONSTRAINT]`, 当前未产出报告所需 long-short/分段诊断 |

代码层结论: 未发现明确方向反转或排序取反 bug。主要问题是上游指标口径和评价产物缺口, 不是用终态绩效调参能解决的问题。

### §3.6 per-anchor 偏差审计意见

#### A4/A5/A6 策略一收益与超额

- 偏差: 年化收益 10.07% vs 17.03%; 年化超额 2.24% vs 8.75%; 超额最大回撤 -31.56% vs -20.72%。
- 偏差幅度: 大。
- 归因标签: `[FACTOR_SPEC]` + `[DATA_CONSUME]`。
- 归因证据: p36 财报景气排名 Spearman 仅 0.3231; 拥挤度换手为 RiceQuant 股票层月换手行业聚合, 非原文可确认的行业直接口径。
- 建议方向: 先补单因子/二因子诊断和财报景气逐行业对账, 再判断是否修数据。
- 优先级: [高]。

#### A7/A8/A9 策略二收益、超额与 IR

- 偏差: 年化收益 11.90% vs 18.05%; 年化超额 4.07% vs 9.77%; IR 未产出。
- 偏差幅度: 大。
- 归因标签: `[FACTOR_SPEC]` + `[EXEC_CONSTRAINT]`。
- 归因证据: 分析师 MA7 主指标与 p36 对齐较好, 但综合景气 Spearman 0.5140, 说明财报和 zscore 组合仍拖累; 当前 backtest 未正式输出 equal-weight benchmark、excess returns、information ratio。
- 建议方向: 固化 benchmark/excess artifact, 补 IR; 同时审查财报景气与 analyst zscore 的标准化方向和窗口。
- 优先级: [高]。

#### A10/A11/A12 策略三基金领先效应

- 偏差: long-only 年化 4.74%; 对行业等权基准诊断年化超额 -4.33%, 与原文 long excess 9.81% 方向相反; long-short 和 2023 以来 long-short 未产出。
- 偏差幅度: 方向相反。
- 归因标签: `[DATA]` + `[EXEC_CONSTRAINT]`。
- 归因证据: 基金 T 因子使用 Gild `negotiablemv` 和主动权益 snapshot 近似 Wind 样本; 当前策略只跑 top3 long-only, 未构造 bottom leg。
- 建议方向: 先补 long-short 诊断产物和基金 T 因子分年度/分截面对账; 若仍方向相反, 回到 Gild/Wind 数据口径核查。
- 优先级: [中]。

#### A13 p36 最新中间指标

- 偏差: 财报 MAE 7.6071/Spearman 0.3231; 分析师主指标 MAE 2.7143/Spearman 0.9130; 综合景气 MAE 6.0000/Spearman 0.5140。
- 偏差幅度: 财报大, 分析师主指标小, 综合中。
- 归因标签: `[FACTOR_SPEC]`。
- 归因证据: EMA15/MA7 搜索已是中间锚点下最优组合之一, 财报指标仍弱, 说明问题更可能在财报源数据/公式层, 不是平滑参数。
- 建议方向: 保留 EMA15/MA7, 不做终态拟合; 优先拆分财报三项逐项对 p36 排名贡献。
- 优先级: [中]。

#### 优化建议汇总

| 建议 | 优先级 | 涉及锚点 |
|---|---|---|
| 在 construct/backtest 产物中补正式行业等权 benchmark、annualized_excess_return、excess_max_drawdown、information_ratio | [高] | A5/A6/A8/A9/A10 |
| 补 A1-A3 单因子/二因子 long-short 诊断, 先验证趋势/拥挤基础层是否已偏离 | [高] | A1/A2/A3/A4/A7 |
| 财报景气逐项对账: ROE、净利、营收、MAD、EMA、4 周边际、截面排名逐层输出 | [中] | A4/A7/A13 |
| 策略三补 top-bottom long-short 与 2023 以来分段诊断, 并复核基金 T 数据口径 | [中] | A10/A11/A12 |
| 不使用终态绩效继续搜索 EMA/MA 参数 | [低/慎重] | A13 |

## §4 SPEC 审计

### §4.1 跨策略一致性

三策略在同一 `exploration/strategy.py` 中共享 MatrixAdapter 预加载、行业 universe、Gild 行业指数交易载体和等权下单逻辑。`check_family_consistency.py` 扫描通过, 未发现共享组件不一致。

### §4.2 SPEC-报告参数对齐

`check_spec_params.py` 解析到 49 个参数, 均有 SPEC 来源记录。已确认的高风险/未披露项:

| 参数 | SPEC 值 | 原文值 | 状态 | 备注 |
|---|---|---|---|---|
| `financial_ema_span` | 15 | 原文只写 EMA | 合规但待复核 | 用户授权按 p36 中间排名搜索 |
| `analyst_ma_window` | 7 | 原文只写 MA | 合规 | 用户授权按 p36 中间排名搜索 |
| `weight_i` | 覆盖比例 × 预测准确性 | 原文给两类来源, 未给组合细节 | 存疑 | GoGoal 可得字段近似 |
| `benchmark` | 行业等权基准 | 行业等权基准 | 缺产物 | SPEC 有定义, backtest artifact 未固化 |
| `commission_multiplier` | 1.0 | 未披露 | 假设 | 后续若对齐报告收益需敏感性检查 |

### §4.3 实现细节对比

`check_impl_details.py` 结果:

| 维度 | 覆盖情况 | 说明 |
|---|---|---|
| 数据预处理 | 部分覆盖 4/10 | 财报 MAD/EMA 已写, 但缺逐层诊断产物 |
| 参数优化 | 部分覆盖 2/9 | MA/EMA 搜索目标明确, 无样本内外优化框架 |
| 标的筛选 | 可能已覆盖 7/13 | 行业 universe 和动态可交易列已处理 |
| 调仓与执行 | 可能已覆盖 7/11 | 月首执行逻辑已有, 但 benchmark/excess artifact 缺失 |
| 资金管理 | 可能已覆盖 7/12 | 等权仓位明确 |
| 评价方式 | 可能已覆盖 5/9 | 年化/回撤有, IR/long-short/excess 仍缺 |

### §4.4 参数拟合行为审计

`check_fitting_behavior.py --round r1` 结果: total=0, findings=[]。

审计结论:
- EMA15/MA7 是中间指标锚点搜索, 不属于终态绩效拟合。
- 未发现 GridSearchCV、optuna、收益率导向参数调整、Sharpe/回撤目标调参等违规痕迹。

## §5 引擎合规

`check_backtest_engine_compliance.py` 已修复旧 guard 导入路径漂移, 本轮结果:

| 检查项 | 结果 |
|---|---|
| 扫描文件数 | 1 |
| 自写 NAV 累乘 | 0 |
| 自定义引擎旁路 | 0 |
| qlib import 残留 | 0 |
| runtime 直接读 parquet | 0 |
| Parity Check | 未配置, 当前 round 未提供标准化 weights/prices 重跑输入 |

引擎层结论: 策略回测走 StrategyBase + RQAlphaPlusRunner 主路径, 未发现引擎旁路。

## §6 经验启示

| 匹配经验 | 类别 | 与本次关联 | 建议 |
|---|---|---|---|
| `agent_data_compromise_violation` | 数据问题 | 数据问题不能通过改参数解决 | 本轮不再搜索终态绩效参数 |
| `diagnosis_priority_chain` | align 方法 | 先查数据消费和因子口径, 再查组合逻辑和执行约束 | A13 财报、A10 基金先走数据/公式审计 |
| `low_vol_dividend_growth_pit_consumption` | PIT 消费 | 双 index / state panel 不可手工 ffill | 当前策略用 MatrixAdapter, 后续诊断也应保持 |

## §7 综合结论

本轮 full align 判定为 **needs_iteration**:

1. forward/backtest 通过, 无 SUSPECT, 无引擎旁路。
2. MA/EMA 参数搜索合规, 但 p36 财报与综合景气中间锚点偏弱。
3. 策略一/二收益和超额显著低于原文, 需要先补单因子/二因子诊断和财报景气逐层对账。
4. 策略三超额方向相反, 且缺 long-short 诊断产物, 不能直接与 p25-p26 对齐。
5. standard gate 不通过。当前不得入库 `strategy.standard`。

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| construct | 当前 | 补 benchmark/excess/IR/long-short 诊断产物, 不改 MA/EMA |
| data repair | 当前 | 若财报/基金逐层对账确认源口径偏离, 刷新或增补 matrix |
| backtest | construct/data 后 | 重新跑三策略与诊断产物 |
| align | backtest 后 | 重新对 A1-A13 做 full align |
| standard | 暂不满足 | 等锚点差距解释充分且用户确认后再入库 |
