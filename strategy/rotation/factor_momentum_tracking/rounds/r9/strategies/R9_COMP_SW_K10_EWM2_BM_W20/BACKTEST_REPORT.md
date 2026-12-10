# Backtest Report — R9_COMP_SW_K10_EWM2_BM_W20

- 生成时间: 2026-06-16T14:53:20

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 3.9918 |
| 年化收益 annualized_return | 0.2968 |
| 年化波动 annualized_vol | 0.2022 |
| Sharpe (NavFrame) | 1.4681 |
| Calmar | 1.2727 |
| 最大回撤 max_drawdown | -0.2332 |
| Turnover | 86.2407 |
| 基准年化 benchmark_annualized_return | 0.0229 |
| 超额年化 excess_annualized_return | 0.2677 |
| 成交笔数 | 6276 |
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
| turnover_sanity | ⚠️ WARN | turnover=86.24 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |