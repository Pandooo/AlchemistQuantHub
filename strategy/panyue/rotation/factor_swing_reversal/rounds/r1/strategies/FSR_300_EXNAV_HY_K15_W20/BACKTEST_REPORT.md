# Backtest Report — FSR_300_EXNAV_HY_K15_W20

- 生成时间: 2026-07-07T12:14:50

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 6.0009 |
| 年化收益 annualized_return | 0.3697 |
| 年化波动 annualized_vol | 0.1997 |
| Sharpe (NavFrame) | 1.8509 |
| Calmar | 1.5386 |
| 最大回撤 max_drawdown | -0.2403 |
| Turnover | 67.2727 |
| 基准年化 benchmark_annualized_return | 0.0229 |
| 超额年化 excess_annualized_return | 0.3390 |
| 成交笔数 | 4861 |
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
| turnover_sanity | ⚠️ WARN | turnover=67.27 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |