# Backtest Report — STD_FACTOR_CALMAR_LONG_CSI1000_V1

- 生成时间: 2026-06-04T09:51:17

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 1.0628 |
| 年化收益 annualized_return | 0.0948 |
| 年化波动 annualized_vol | 0.2269 |
| Sharpe (NavFrame) | 0.4180 |
| Calmar | 0.2522 |
| 最大回撤 max_drawdown | -0.3761 |
| Turnover | 54.4770 |
| 基准年化 benchmark_annualized_return | 0.0326 |
| 超额年化 excess_annualized_return | 0.0603 |
| 成交笔数 | 14453 |
| Portfolio 行数 | 2015 |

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
| turnover_sanity | ⚠️ WARN | turnover=54.48 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |