# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: full
> Round: r5
> 审计重点: r4 拥挤度公式修复后的结果对齐

## §0 概览

r5 按 r4 align report 和用户确认执行: 不改基金 T 符号, 将拥挤度的 volatility 和 beta 从行业指数口径改为股票层口径。具体实现为:

- turnover: RiceQuant 个股月换手率, PIT 中信一级行业等权聚合后做 3 个月滚动均值。
- volatility: RiceQuant 个股 close 计算 63 交易日个股收益波动率, PIT 行业等权聚合。
- beta: RiceQuant 个股 close 计算个股相对全 A 等权收益的 63 交易日 beta, PIT 行业等权聚合。

结论: **partial_aligned_not_standard_ready**。

拥挤度方向已修复, A2 从 r4 的 -2.18% 改善到 1.75%, crowd alpha Rank IC 从 0.0089 提升到 0.0184; 策略一和策略二的终态结果也明显改善。但 A2 仍低于原文 4.11%, 策略二 A7-A9 仍低于原文, 策略三 A10-A12 继续方向不通过。因此本轮不进入 standard。

## §3 结果差距审查

### §3.1 策略终态锚点

| 锚点 | 原文值 | r4 | r5 | 判定 |
|---|---:|---:|---:|---|
| A4 策略一年化收益 | 17.03% | 10.07% | 15.43% | below/接近区间 |
| A5 策略一年化超额 | 8.75% | 2.08% | 7.05% | below/明显改善 |
| A6 策略一超额最大回撤 | -20.72% | -31.56% | -16.64% | within/更优 |
| A7 策略二年化收益 | 18.05% | 11.90% | 14.10% | below |
| A8 策略二年化超额 | 9.77% | 3.78% | 5.82% | below |
| A9 策略二信息比率 | 1.19 | 0.44 | 0.71 | below |
| A10 策略三多头年化超额 | 9.81% | -3.64% | -3.64% | fail |
| A11 策略三多空年化收益 | 13.75% | -4.77% | -4.77% | fail |
| A12 策略三 2023 以来多空 | 16.34% | -3.06% | -3.06% | fail |

### §3.2 中间因子锚点

| 锚点 | 原文值 | r4 | r5 | 判定 |
|---|---:|---:|---:|---|
| A1 趋势多空年化 | 9.43% | 9.27% | 9.27% | within |
| A2 拥挤度多空年化 | 4.11% | -2.18% | 1.75% | below/方向修复 |
| A3 趋势+拥挤多空年化 | 11.82% | 9.26% | 9.43% | below |
| A13 p36 trend Spearman | 原文排名表 | 0.9622 | 0.9622 | strong |
| A13 p36 crowd Spearman | 原文排名表 | 0.7553 | 0.7833 | improved |
| A13 p36 financial Spearman | 原文排名表 | 0.3354 | 0.3354 | weak |
| A13 p36 composite Spearman | 原文排名表 | 0.5326 | 0.5326 | medium |
| A13 p36 fund Spearman | 原文排名表 | -0.8139 | -0.8139 | fail |

### §3.3 A14 IC 审计

| factor | r4 alpha Rank IC | r5 alpha Rank IC | r5 IC t | 判定 |
|---|---:|---:|---:|---|
| trend | 0.0429 | 0.0429 | 1.64 | stable |
| crowd_alpha | 0.0089 | 0.0184 | 0.85 | improved but weak |
| two_dim | 0.0538 | 0.0511 | 2.33 | stable |
| financial | 0.0271 | 0.0271 | 1.55 | stable |
| composite | 0.0471 | 0.0471 | 2.64 | stable |
| fund | -0.0011 | -0.0011 | -0.06 | fail |

### §3.4 拥挤度组件

| component | long-short ann | alpha Rank IC | IC t | p36 Spearman | 判定 |
|---|---:|---:|---:|---:|---|
| turnover_stock_z | 2.72% | 0.0404 | 1.49 | 0.8385 | 有效 |
| vol_stock_z | 1.64% | 0.0324 | 1.24 | 0.7449 | 有效 |
| beta_stock_calc_z | -2.05% | 0.0094 | 0.36 | 0.2293 | 单项弱 |
| crowd_strategy_panel | 1.75% | 0.0184 | 0.85 | 0.7833 | r5 主口径, below |
| crowd_stock_vol_barra_beta | 8.66% | 0.0430 | 1.57 | 0.0317 | 绩效强但 p36 错位, 不采用 |

说明: diagnostics 保留了 `crowd_stock_vol_beta_recalc` 独立重算面板, 其数值与策略 panel 仅有 1e-7 量级差异; 报告判定以实际策略日频 ffill 后的 `crowd_strategy_panel` 为准。

## §3.6 per-anchor 偏差审计意见

| 锚点 | 偏差 | 归因标签 | 证据 | 建议 | 优先级 |
|---|---|---|---|---|---|
| A2 拥挤度 | 中等 below | [FACTOR_SPEC]/[DATA] | r5 已修复 vol/beta 公式, IC 改善但 beta 单项仍弱; Barra beta 绩效强但 p36 失配 | 暂不换 Barra; 继续检查 beta 市场基准和股票收益复权/停牌处理 | 中 |
| A7-A9 策略二 | 中等 below | [FACTOR_SPEC]/[DATA] | composite IC 正且 p36 Spearman 0.5326, 但终态仍低于原文; 分析师/财报层还有供应商与未披露权重差异 | 优先复核分析师 weight_i 预测准确性映射和财报 financial 排名弱项 | 中 |
| A10-A12 策略三 | 方向失败 | [FACTOR_SPEC]/[DATA] | fund IC -0.0011, p36 Spearman -0.8139; 用户已确认不做符号翻转 | 深入检查基金 T 因子原始公式、基金样本、披露生效日和流通市值口径 | 高 |

## §4 SPEC 审计

- SPEC §4.1.2 和 §5.2 已同步 r5 实现, 明确拥挤度 vol/beta 为股票层计算后 PIT 行业等权聚合。
- 参数拟合扫描 0 findings。
- 自动 `spec_diff.py` 对 SPEC.9.3 的 14 个手工锚点无法自动映射, 已用 diagnostics CSV 手工对账。
- 未新增终态绩效导向参数; r5 只修复 r4 align 已定位的公式口径。

## §5 引擎合规

| 检查项 | 结果 |
|---|---|
| backtest | 3/3 strategies PASS, no SUSPECT |
| artifact validation | PASS |
| engine static compliance | 0 violations, scanned 1 strategy file |
| fitting behavior | 0 findings |
| `check_result_gaps.py` | 当前报告模板无法解析汇总表, 非阻塞 |
| matrix 水位 | RiceQuant quote/turnover raw watermark 2026-06-02 > matrix watermark 2026-06-01; 本轮回测截止 2026-05-22, 不影响 r5, standard 前应刷新 |

## §7 综合结论

r5 不进入 standard。

已解决: 拥挤度实现不符合原文 p6 的主要公式偏差。策略一显著改善, 年化收益进入 SPEC 预期区间附近, 超额回撤优于原文锚点。

未解决:

- A2 仍 below, crowd alpha 只有弱正 IC。
- 策略二仍低于 A7-A9, 需要继续审查分析师/财报景气层。
- 策略三仍 blocked, 基金 T 层与 p36/多空锚点方向相反。

## §8 下一步路由

| 路由 | 条件 | 说明 |
|---|---|---|
| construct r6 | 继续推进 | 优先检查策略三基金 T 因子公式/样本/披露日; 并审查策略二分析师 weight_i 和财报弱项 |
| data refresh | standard 前 | 用 data-pipeline-update 刷新 `ricequant_cn_eq_stock_quote_1d_close` 与 `ricequant_cn_eq_stock_turnover_1d_month` |
| standard | 暂缓 | 需至少解决策略三 blocked, 并使策略二终态锚点达到可接受区间 |
