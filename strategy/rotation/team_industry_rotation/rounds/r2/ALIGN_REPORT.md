# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: full
> 审计模式: 标准审计
> Round: r2
> SPEC 版本: 0.1.0
> 原始来源: TEAM行业轮动策略：四主体行为解构与信号合成 (天风证券)

## §0 概览

r2 按 r1 align 建议补齐诊断产物, 未改三只策略交易规则, 未改 `financial_ema_span=15` / `analyst_ma_window=7`, 未用终态绩效调参。

| 项 | 数 |
|---|---:|
| 终态锚点 | 9 |
| 单因子/二因子诊断锚点 | 3 |
| p36 截面排名字段 | 5 |
| 明确 within | 2 |
| below / worse | 7 |
| flag | 5 |
| unmatched | 0 |

结论: r2 不是 standard-ready。诊断已把偏差收窄到三块: 拥挤度收益口径、财报景气口径、基金 T 因子方向/数据口径。

## §3 结果差距审查

### §3.1 锚点对齐

自动 `spec_diff.py --round r2` 仍无法解析 SPEC.9 手工锚点。本报告以 r2 diagnostics 产物对账:

- `diagnostics/factor_long_short_metrics.csv`
- `diagnostics/strategy_excess_metrics.csv`
- `diagnostics/fund_long_short_metrics.csv`
- `diagnostics/p36_rank_summary.csv`
- `diagnostics/financial_component_layers.csv`

#### §3.1.1 终态指标锚点

| 锚点 | 原文值 | r2 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| A4 策略一年化收益 | 17.03% | 10.07% | -6.96pp | below |
| A5 策略一年化超额 | 8.75% | 2.08% | -6.67pp | below |
| A6 策略一超额最大回撤 | -20.72% | -31.56% | 更深 10.84pp | below/worse |
| A7 策略二年化收益 | 18.05% | 11.90% | -6.15pp | below |
| A8 策略二年化超额 | 9.77% | 3.78% | -5.99pp | below |
| A9 策略二信息比率 | 1.19 | 0.4402 | -63.0% | below |
| A10 策略三 top3 多头年化超额 | 9.81% | -3.64% | 方向相反 | flag |
| A11 策略三 top3-bottom3 多空年化 | 13.75% | -4.23% | 方向相反 | flag |
| A12 策略三 2023 以来多空年化 | 16.34% | -0.85% | 方向相反 | flag |

#### §3.1.2 单因子/二因子诊断锚点

| 锚点 | 原文值 | r2 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| A1 趋势 top5-bottom5 多空年化 | 9.43% | 9.27% | -0.16pp | within |
| A2 拥挤度 top5-bottom5 多空年化 | 4.11% | -2.18% | 方向相反 | flag |
| A3 趋势+拥挤二维多空年化 | 11.82% | 9.26% | -2.56pp | below |

#### §3.1.3 p36 最新截面排名

| 字段 | r2 MAE | r2 Spearman | 判定 |
|---|---:|---:|---|
| trend | 1.7857 | 0.9622 | within |
| crowd | 4.1429 | 0.7553 | rank within, return fail |
| financial | 7.5357 | 0.3354 | flag |
| composite | 5.9286 | 0.5326 | below |
| fund | 13.1429 | -0.8106 | flag |

### §3.2 数据合约复审

| 检查项 | 当前结果 | 对偏差的解释 |
|---|---|---|
| 趋势 | A1 9.27% vs 9.43%, p36 Spearman 0.9622 | 趋势层基本复现, 不是主要瓶颈 |
| 拥挤度 | p36 截面 rank 尚可, 但 A2 多空方向相反 | 截面方向不等于历史收益复现; 重点查换手率、beta、vol 三项历史口径和行业成分聚合 |
| 财报景气 | p36 financial Spearman 0.3354 | 策略一/二收益缺口的高嫌疑源 |
| 综合景气 | p36 composite Spearman 0.5326 | 分析师主指标不差, 但财报和 zscore 组合拖累 |
| 基金 T | p36 fund Spearman -0.8106, A10-A12 全方向相反 | 高概率为基金 T 因子符号、delta_w 方向或 Wind/Gild 样本口径问题 |
| matrix 水位 | turnover raw watermark 2026-06-02 > matrix 2026-06-01 | 当前回测截至 2026-05-22, 不是本轮主要偏差源, 但 standard 前需刷新 |

### §3.3 显性信息对比

| 环节 | 原文 | r2 诊断 | 等价性 |
|---|---|---|---|
| 趋势 | top5/bottom5 月频多空 | 已补, 结果接近 | 等价 |
| 拥挤度 | 低拥挤 top5 多头, 高拥挤 top5 空头 | 已补, 结果方向相反 | 公式框架等价, 数据口径不等价嫌疑 |
| 二维打分 | `1.01*Trend_rank + (-Crowd_rank)` | 已补, 9.26% vs 11.82% | 部分等价, 被拥挤度拖累 |
| 策略一/二超额 | 行业等权基准 | r2 已补 diagnostics | 评价产物已补 |
| 策略三 | top3/bottom3 季度多空 | r2 已补, 方向相反 | 组合诊断已补, 上游 T 因子不等价嫌疑 |

### §3.4 隐含信息对比

| 隐含决策 | 当前状态 | 判定 |
|---|---|---|
| EMA15/MA7 | 仍只来自 p36 中间排名搜索 | 合规, 不继续调参 |
| 拥挤度换手率 | RiceQuant 个股月换手率按 PIT 行业聚合 | 存疑, 需拆三项贡献 |
| 基金 T `delta_w` 与 `fund_score` 符号 | Gild 管线实现, p36 fund 强负相关 | 高风险, 需回到数据构建脚本审计 |
| benchmark | r2 已补行业等权诊断 | 可继续固化为 backtest 标准产物 |

### §3.5 代码偏差判定

| 文件/位置 | 发现 | 归因 |
|---|---|---|
| `exploration/strategy.py` 趋势构造 | A1 与 p36 trend 均接近原文 | 非瓶颈 |
| `exploration/strategy.py` 拥挤度构造 | p36 rank 尚可但 A2 收益反向 | `[DATA_CONSUME]` / `[FACTOR_SPEC]` |
| `exploration/strategy.py` 财报构造 | p36 financial 弱 | `[FACTOR_SPEC]` |
| `exploration/strategy.py` 基金信号消费 | top3 long-only 与 top3-bottom3 均弱 | `[DATA]` / `[FACTOR_SPEC]` |
| `exploration/diagnostics.py` | 只生成 r2 diagnostics, 不参与交易 | 合规 |

未发现 StrategyBase/RQAlphaPlusRunner 旁路、排序明显取反、运行时直读 parquet 等实现 bug。

### §3.6 per-anchor 偏差审计意见

#### A1 趋势诊断

- 偏差: 9.27% vs 9.43%。
- 归因标签: 无。
- 建议方向: 接受趋势层; 后续不要在趋势层调参。
- 优先级: [低]。

#### A2 拥挤度诊断

- 偏差: -2.18% vs 4.11%, 方向相反。
- 归因标签: `[DATA_CONSUME]` + `[FACTOR_SPEC]`。
- 证据: p36 crowd 截面 Spearman 0.7553, 但历史 top5-bottom5 收益反向, 说明最新截面方向大体对, 历史动态/组成项口径不对。
- 建议方向: 拆 `turnover_ratio_z`、`vol_ratio_z`、`beta_ratio_z` 三项 long-short; 优先复核换手率是否应使用行业成分股过去 3 个月换手率均值而非月度 turnover matrix。
- 优先级: [高]。

#### A3 二维打分

- 偏差: 9.26% vs 11.82%。
- 归因标签: `[FACTOR_SPEC]`。
- 证据: A1 趋势通过, A2 拥挤度失败; 二维打分不足主要由拥挤度贡献。
- 建议方向: 待 A2 修复后重跑。
- 优先级: [中]。

#### A4-A9 策略一/二

- 偏差: 策略一/二收益、超额与 IR 均显著低于原文。
- 归因标签: `[FACTOR_SPEC]` + `[DATA_CONSUME]`。
- 证据: 趋势已通过; 拥挤度失败; p36 financial Spearman 0.3354; composite Spearman 0.5326。
- 建议方向: 先修拥挤度三项与财报景气逐层口径, 暂不改策略规则。
- 优先级: [高]。

#### A10-A12 策略三

- 偏差: 多头超额和多空收益均方向相反。
- 归因标签: `[DATA]` + `[FACTOR_SPEC]`。
- 证据: p36 fund Spearman -0.8106, 说明行业 T 因子截面几乎与原文反向。
- 建议方向: 进入 data/construct 审计 `gild_cn_eq_industry_fund_portfolio_quarterly_t_leading_score` 构建逻辑: `delta_w` 符号、`fund_t_leading_score` 大小方向、`stock_hot` 方向、主动权益基金样本、流通市值字段。
- 优先级: [高]。

#### A13 p36 财报/综合/基金

- 偏差: financial 和 fund 均为 flag, composite below。
- 归因标签: `[FACTOR_SPEC]` + `[DATA]`。
- 建议方向: 财报拆 ROE/净利/营收逐项; 基金先做符号审计再谈供应商替换。
- 优先级: [高]。

## §4 SPEC 审计

### §4.1 跨策略一致性

三策略仍在同一 `strategy.py` 内共享 universe、交易载体、prepare 信号预加载与等权 rebalance。r2 未改交易代码。

### §4.2 SPEC-报告参数对齐

`check_spec_params.py` 解析 49 个参数。r2 没有新增策略参数。`diagnostics.py` 只把 SPEC.9 里的锚点字段落成产物。

### §4.3 实现细节对比

`check_impl_details.py` 仍提示数据预处理和评价方式为部分覆盖。r2 已补评价产物, 但数据预处理仍需拆分:

- 拥挤度三项: turnover/vol/beta。
- 财报三项: ROE/净利/营收。
- 基金 T: fund score、delta_w、industry aggregation。

### §4.4 参数拟合行为审计

`check_fitting_behavior.py --round r2` 结果: total=0, findings=[]。

说明: r2 新增 diagnostics.py 后, 已将 analysis-only 文件排除出拟合审计。诊断脚本里的 long/short/年份遍历不是参数搜索。

## §5 引擎合规

`check_backtest_engine_compliance.py` 结果:

| 检查项 | 结果 |
|---|---|
| 扫描运行时策略文件数 | 1 |
| 静态违规 | 0 |
| Parity Check | 未配置, 当前 round 未提供标准化 weights/prices 重跑输入 |

引擎层结论: 合规。

## §6 经验启示

| 经验 | 本轮应用 |
|---|---|
| `diagnosis_priority_chain` | 已先定位趋势通过, 再集中到拥挤/财报/基金 |
| `agent_data_compromise_violation` | 未用终态绩效改 MA/EMA 或策略规则 |
| `low_vol_dividend_growth_pit_consumption` | diagnostics 继续走 MatrixAdapter / strategy prepare panel |

## §7 综合结论

r2 full align 判定为 **needs_data_and_formula_iteration**:

1. r2 解决了 r1 的诊断缺口, 所有 SPEC.9 核心锚点均有可审计产物。
2. 趋势层基本复现, 可视为通过。
3. 拥挤度 long-short 方向相反, 是策略一/二偏差的第一优先级。
4. 财报景气 p36 对齐弱, 是策略一/二偏差的第二优先级。
5. 基金 T p36 排名强负相关且收益方向相反, 策略三不通过。
6. 当前不得进入 `/auto-strategy-replicate:standard`。

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| construct | 当前 | 拆拥挤度三项和财报三项诊断, 审计基金 T 符号 |
| data repair | 高概率 | 若确认 `delta_w` / `fund_t_leading_score` / turnover 聚合口径错误, 修 data pipeline 并重建 matrix |
| backtest | 修复后 | 重新跑 r3 |
| align | backtest 后 | 重点复查 A2/A3/A4-A13 |
| standard | 暂不满足 | 至少 A2、A10-A12 不得为方向相反 |
