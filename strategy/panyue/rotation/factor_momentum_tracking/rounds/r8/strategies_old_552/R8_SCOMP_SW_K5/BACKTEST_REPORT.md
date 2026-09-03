# Backtest Report — R8_SCOMP_SW_K5

- 生成时间: 2026-06-15T21:22:00

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 2.9531 |
| 年化收益 annualized_return | 0.1328 |
| 年化波动 annualized_vol | 0.2301 |
| Sharpe (NavFrame) | 0.5774 |
| Calmar | 0.3126 |
| 最大回撤 max_drawdown | -0.4249 |
| Turnover | 101.9798 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | 0.1064 |
| 成交笔数 | 7033 |
| Portfolio 行数 | 2778 |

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
| turnover_sanity | ⚠️ WARN | turnover=101.98 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |