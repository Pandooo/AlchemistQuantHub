# Backtest Report — R10_MKTZ_BLEND30_SW_K15_BM_D1

- 生成时间: 2026-06-17T12:20:23

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 6.0177 |
| 年化收益 annualized_return | 0.3702 |
| 年化波动 annualized_vol | 0.2150 |
| Sharpe (NavFrame) | 1.7217 |
| Calmar | 1.5551 |
| 最大回撤 max_drawdown | -0.2380 |
| Turnover | 83.4996 |
| 基准年化 benchmark_annualized_return | 0.0229 |
| 超额年化 excess_annualized_return | 0.3395 |
| 成交笔数 | 5821 |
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
| turnover_sanity | ⚠️ WARN | turnover=83.50 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |