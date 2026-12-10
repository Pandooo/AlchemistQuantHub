# Backtest Report — FMT_H3_N2_IC_CI_W6_C1_V1

- 生成时间: 2026-06-12T16:22:03

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.3498 |
| 年化收益 annualized_return | -0.0383 |
| 年化波动 annualized_vol | 0.2333 |
| Sharpe (NavFrame) | -0.1642 |
| Calmar | -0.0629 |
| 最大回撤 max_drawdown | -0.6095 |
| Turnover | 143.6055 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | -0.0607 |
| 成交笔数 | 19441 |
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
| turnover_sanity | ⚠️ WARN | turnover=143.61 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |