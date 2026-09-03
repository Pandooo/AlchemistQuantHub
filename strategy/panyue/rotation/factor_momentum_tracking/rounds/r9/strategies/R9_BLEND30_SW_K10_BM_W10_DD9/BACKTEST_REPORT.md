# Backtest Report — R9_BLEND30_SW_K10_BM_W10_DD9

- 生成时间: 2026-06-16T15:26:02

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 4.3543 |
| 年化收益 annualized_return | 0.3116 |
| 年化波动 annualized_vol | 0.2038 |
| Sharpe (NavFrame) | 1.5287 |
| Calmar | 1.3308 |
| 最大回撤 max_drawdown | -0.2341 |
| Turnover | 63.9474 |
| 基准年化 benchmark_annualized_return | 0.0229 |
| 超额年化 excess_annualized_return | 0.2822 |
| 成交笔数 | 4855 |
| Portfolio 行数 | 1560 |

## 图表

![Long NAV](charts/long_nav.png)

![NAV](charts/nav.png)

![Drawdown](charts/drawdown.png)

![Annual Summary](charts/annual_table_actual.png)

![Annual Heatmap](charts/annual_heatmap.png)

![Portfolio Exposure](charts/portfolio_exposure.png)

![Trade Activity](charts/trade_activity.png)


## 业务嗅探

ℹ️ WARN — 不阻止 standard, 但建议关注

| 检测 | 状态 | 详情 |
|---|---|---|
| extreme_metrics | ✅ OK | — |
| unrealistic_drawdown | ✅ OK | — |
| nav_jumps | ✅ OK | — |
| turnover_sanity | ⚠️ WARN | turnover=63.95 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |