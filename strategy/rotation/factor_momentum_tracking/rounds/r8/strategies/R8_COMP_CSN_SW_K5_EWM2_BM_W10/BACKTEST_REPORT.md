# Backtest Report — R8_COMP_CSN_SW_K5_EWM2_BM_W10

- 生成时间: 2026-06-16T15:20:47

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 9.5885 |
| 年化收益 annualized_return | 0.2388 |
| 年化波动 annualized_vol | 0.2311 |
| Sharpe (NavFrame) | 1.0332 |
| Calmar | 0.7233 |
| 最大回撤 max_drawdown | -0.3301 |
| Turnover | 121.0462 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | 0.2099 |
| 成交笔数 | 8762 |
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
| turnover_sanity | ⚠️ WARN | turnover=121.05 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |