# Backtest Report — LIANGYI_SIXIANG_CTA_CSI500_V1

- 生成时间: 2026-06-17T14:22:14

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.7987 |
| 年化收益 annualized_return | 0.0569 |
| 年化波动 annualized_vol | 0.1756 |
| Sharpe (NavFrame) | 0.3240 |
| Calmar | 0.1272 |
| 最大回撤 max_drawdown | -0.4476 |
| Turnover | 107.4805 |
| 基准年化 benchmark_annualized_return | — |
| 超额年化 excess_annualized_return | — |
| 成交笔数 | 115 |
| Portfolio 行数 | 2674 |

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
| turnover_sanity | ⚠️ WARN | turnover=107.48 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |