# Construct Log - TEAM行业轮动三策略复现

- round: r2
- phase: construct
- status: PASS
- plugin: auto-strategy-replicate
- strategy file: `exploration/strategy.py`
- diagnostic file: `exploration/diagnostics.py`
- SPEC: `SPEC.md`

## 1. 本轮边界

r2 按 r1 full align 建议迭代, 只补诊断与评价产物:

- 补行业等权 benchmark、annualized excess、excess max drawdown、information ratio。
- 补 A1-A3 趋势/拥挤/二维打分 top5-bottom5 月频 long-short 诊断。
- 补 A10-A12 基金 T 因子 top3-bottom3 季报事件 long-short 诊断。
- 补 p36 最新指标截面排名对账与财报景气逐层中间产物。

不改动:

- 不改 `financial_ema_span=15`。
- 不改 `analyst_ma_window=7`。
- 不改三只 Strategy 的交易规则、排序方向、持仓数或回测区间。
- 不使用年化收益、Sharpe、回撤等终态绩效做参数搜索。

## 2. 原文诊断规则复核

- p5: 趋势指标月频调仓, 多头选趋势最强 5 个中信一级行业, 空头选趋势最弱 5 个。
- p7: 拥挤度指标月频调仓, 多头选拥挤度最低 5 个中信一级行业, 空头选拥挤度最高 5 个。
- p8: 趋势+拥挤二维打分月频调仓, 多头选 2D_Score 最高 5 个, 空头选最低 5 个。
- p25-p26: 基金 T 行业因子季度调仓, top3 多头、bottom3 空头, 对账多头超额和多空收益。

## 3. 新增产物

`exploration/diagnostics.py` 会写入 `rounds/r2/diagnostics/`:

- `strategy_excess_metrics.csv/json`
- `factor_long_short_metrics.csv`
- `factor_diagnostic_nav.csv`
- `fund_long_short_metrics.csv`
- `fund_top3_bottom3_nav.csv`
- `p36_rank_comparison.csv`
- `p36_rank_summary.csv`
- `financial_component_layers.csv`
- `DIAGNOSTICS_REPORT.md`

## 4. Next

进入 `/auto-strategy-replicate:backtest` 复跑三策略, 然后运行 diagnostics 并进入 full align。
