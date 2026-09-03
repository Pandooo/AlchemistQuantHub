# Backtest Report — R14_300_SHCAL_D1

- 生成时间: 2026-06-19T07:51:01

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 6.1930 |
| 年化收益 annualized_return | 0.3754 |
| 年化波动 annualized_vol | 0.2142 |
| Sharpe (NavFrame) | 1.7524 |
| Calmar | 1.6914 |
| 最大回撤 max_drawdown | -0.2219 |
| Turnover | 84.9159 |
| 基准年化 benchmark_annualized_return | 0.0268 |
| 超额年化 excess_annualized_return | 0.3394 |
| 成交笔数 | 5859 |
| Portfolio 行数 | 1561 |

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
| turnover_sanity | ⚠️ WARN | turnover=84.92 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |