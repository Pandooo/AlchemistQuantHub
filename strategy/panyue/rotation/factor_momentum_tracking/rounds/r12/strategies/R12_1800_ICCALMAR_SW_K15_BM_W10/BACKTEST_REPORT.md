# Backtest Report — R12_1800_ICCALMAR_SW_K15_BM_W10

- 生成时间: 2026-06-17T20:08:21

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 5.1189 |
| 年化收益 annualized_return | 0.3402 |
| 年化波动 annualized_vol | 0.2406 |
| Sharpe (NavFrame) | 1.4136 |
| Calmar | 1.1698 |
| 最大回撤 max_drawdown | -0.2908 |
| Turnover | 75.2984 |
| 基准年化 benchmark_annualized_return | 0.0504 |
| 超额年化 excess_annualized_return | 0.2759 |
| 成交笔数 | 17476 |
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
| turnover_sanity | ⚠️ WARN | turnover=75.30 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |