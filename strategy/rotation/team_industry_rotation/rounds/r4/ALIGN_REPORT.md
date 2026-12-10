# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: full
> Round: r4
> 审计重点: 拥挤度三组件 + next-month Rank IC

## §0 概览

r4 延续用户选择 B: 不对基金 T 做符号校准, 保持公式文本优先。此轮只深入检查拥挤度因子, 并将因子 IC 加为 A14 补充诊断锚点。

结论: **needs_crowd_formula_update**。当前拥挤度实现中, 换手率是股票层行业聚合, 但波动率和 beta 用的是行业指数收益; 原文 p6 明确写“提取行业所有成分股, 等权平均所有成分股过去3个月换手率(波动率/beta)”。r4 诊断显示把 vol/beta 改成股票层口径后, A2 与 IC 均显著改善。

## §3 结果差距审查

### §3.1 核心锚点

| 锚点 | 原文值 | r4 当前实现 | 判定 |
|---|---:|---:|---|
| A1 趋势多空年化 | 9.43% | 9.27% | within |
| A2 拥挤度多空年化 | 4.11% | -2.18% | fail |
| A3 趋势+拥挤多空年化 | 11.82% | 9.26% | below |
| A14 crowd alpha Rank IC | 原文未披露 | 0.0089, t=0.39 | weak |

### §3.2 核心因子 IC

| factor | alpha Rank IC | IC t | hit rate | 解读 |
|---|---:|---:|---:|---|
| trend | 0.0429 | 1.64 | 59.06% | 与 A1 通过一致 |
| crowd_alpha | 0.0089 | 0.39 | 50.88% | 当前拥挤度 alpha 信息弱 |
| two_dim | 0.0538 | 2.38 | 57.89% | 趋势仍提供主贡献 |
| financial | 0.0271 | 1.55 | 50.88% | 有弱正信息 |
| composite | 0.0471 | 2.64 | 55.56% | 策略二景气层并非完全失效 |
| fund | -0.0011 | -0.06 | 47.95% | 策略三仍 blocked |

### §3.3 拥挤度三组件拆解

| component | long-short ann | alpha Rank IC | IC t | p36 Spearman | 判定 |
|---|---:|---:|---:|---:|---|
| turnover_stock_z | 2.72% | 0.0404 | 1.49 | 0.8385 | 通过/有效 |
| vol_index_z | -4.08% | 0.0009 | 0.03 | 0.7214 | 历史收益失效 |
| beta_index_z | -7.88% | -0.0120 | -0.40 | 0.3957 | 明确拖累 |
| crowd_strategy_panel | -2.18% | 0.0089 | 0.39 | 0.7553 | 当前实现不通过 |
| vol_stock_z | 1.64% | 0.0324 | 1.24 | 0.7449 | 原文口径候选改善 |
| beta_stock_calc_z | -2.05% | 0.0094 | 0.36 | 0.2293 | 单项弱, 但组合改善 |
| crowd_stock_vol_beta | 5.45% | 0.0340 | 1.23 | 0.7833 | 最符合原文 p6 + 用户 RiceQuant 优先 |
| crowd_stock_vol_barra_beta | 8.66% | 0.0430 | 1.57 | 0.0317 | 绩效好但 p36 不匹配, 且不符合 RiceQuant 优先 |

### §3.4 关键归因

当前 `exploration/strategy.py` 的 `_build_crowd()`:

- turnover: RiceQuant 个股月换手率 -> 行业均值 -> 3个月均值, 符合原文。
- volatility: 使用 Gild 行业指数收益 63日波动率, 不符合原文“成分股等权平均过去3个月波动率”。
- beta: 使用 Gild 行业指数相对行业等权基准滚动 beta, 不符合原文“成分股等权平均过去3个月 beta”。

因此 A2 方向错误的优先修复项不是调参, 而是把 vol/beta 从行业指数口径改为股票层聚合口径。

## §4 SPEC 审计

已在 SPEC.9.3 新增 A14: 核心因子与拥挤度组件 next-month Rank IC。该锚点是用户补充诊断锚点, 原文未披露数值, 不能单独作为报告 pass/fail 数值, 但可用于判断方向、组件贡献和候选公式优先级。

SPEC.4.1.2 当前文字已含原文“成分股层面”要求, 但策略实现未完全匹配。下一轮应先更新 SPEC 的实现映射说明, 明确:

- `volatility_ratio`: RiceQuant stock close 计算个股 63 日波动率, 按 PIT 中信一级行业等权平均。
- `beta_ratio`: RiceQuant stock close 计算个股 63 日 beta, 市场基准用全 A 可见股票等权收益或报告等权基准; 当前 r4 候选使用全 A 可见股票等权收益。
- 继续保留 `mkt_cn_eq_stock_barra_cne5_1d_beta` 为诊断替代, 不作为主复现输入。

## §5 引擎合规

| 检查项 | 结果 |
|---|---|
| backtest artifacts | PASS, 3/3 strategies complete |
| fitting behavior | 0 findings |
| BacktestEngineGuard | 合规, 扫描 1 个运行时策略文件, 0 违规 |
| spec_diff | 14 个手工锚点无法自动映射, 无池不匹配 |
| matrix 水位 | RiceQuant quote/turnover raw watermark 2026-06-02 > matrix 2026-06-01; 当前回测结束 2026-05-22, standard 前需刷新 |

## §7 综合结论

r4 判定为 **needs_crowd_formula_update**:

1. 不改基金 T 符号, 策略三继续 blocked。
2. 拥挤度偏差已定位到 vol/beta 的行业指数口径。
3. 最优下一轮不是调参, 而是按原文 p6 把 vol/beta 改成股票层等权聚合。
4. 候选 `crowd_stock_vol_beta` 同时改善 A2 多空、IC 和 p36, 且符合“除行业/指数外尽量 RiceQuant”的约束。

## §8 下一步路由

| 路由 | 条件 | 说明 |
|---|---|---|
| construct r5 | 用户确认 | 先改 SPEC 实现映射说明, 再把 strategy `_build_crowd()` 的 vol/beta 改为股票层口径 |
| backtest r5 | construct 后 | 检查策略一/二 A2/A3/A4-A9 是否改善 |
| align r5 | backtest 后 | 继续保留 A14 IC 作为组件诊断 |
