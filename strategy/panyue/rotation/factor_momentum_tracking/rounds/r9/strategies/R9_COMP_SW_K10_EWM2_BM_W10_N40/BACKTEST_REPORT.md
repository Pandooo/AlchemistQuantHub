# Backtest Report — R9_COMP_SW_K10_EWM2_BM_W10_N40

- 生成时间: 2026-06-16T14:48:31

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 3.3703 |
| 年化收益 annualized_return | 0.2692 |
| 年化波动 annualized_vol | 0.1977 |
| Sharpe (NavFrame) | 1.3615 |
| Calmar | 1.1643 |
| 最大回撤 max_drawdown | -0.2312 |
| Turnover | 62.5433 |
| 基准年化 benchmark_annualized_return | 0.0229 |
| 超额年化 excess_annualized_return | 0.2408 |
| 成交笔数 | 6435 |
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
| turnover_sanity | ⚠️ WARN | turnover=62.54 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |