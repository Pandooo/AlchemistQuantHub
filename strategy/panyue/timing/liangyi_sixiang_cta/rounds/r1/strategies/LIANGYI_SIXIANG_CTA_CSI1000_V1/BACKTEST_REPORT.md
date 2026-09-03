# Backtest Report — LIANGYI_SIXIANG_CTA_CSI1000_V1

- 生成时间: 2026-06-17T14:22:09

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.0860 |
| 年化收益 annualized_return | 0.0094 |
| 年化波动 annualized_vol | 0.1793 |
| Sharpe (NavFrame) | 0.0523 |
| Calmar | 0.0224 |
| 最大回撤 max_drawdown | -0.4192 |
| Turnover | 84.9571 |
| 基准年化 benchmark_annualized_return | — |
| 超额年化 excess_annualized_return | — |
| 成交笔数 | 97 |
| Portfolio 行数 | 2227 |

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
| turnover_sanity | ⚠️ WARN | turnover=84.96 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |