# Backtest Report — R14_allA_SHCAL_D1

- 生成时间: 2026-06-19T08:22:08

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 18.3396 |
| 年化收益 annualized_return | 0.6137 |
| 年化波动 annualized_vol | 0.2666 |
| Sharpe (NavFrame) | 2.3014 |
| Calmar | 1.6666 |
| 最大回撤 max_drawdown | -0.3682 |
| Turnover | 97.4357 |
| 基准年化 benchmark_annualized_return | 0.0553 |
| 超额年化 excess_annualized_return | 0.5291 |
| 成交笔数 | 21208 |
| Portfolio 行数 | 1561 |

## 图表

![Long NAV](charts/long_nav.png)

![NAV](charts/nav.png)

![Drawdown](charts/drawdown.png)

![Annual Summary](charts/annual_table_actual.png)

![Annual Heatmap](charts/annual_heatmap.png)

![Portfolio Exposure](charts/portfolio_exposure.png)

![Trade Activity](charts/trade_activity.png)


## 业务嗅探

**⚠️ SUSPECT 触发 — 阻止 standard 入库, 必须排查上游或显式覆盖**

| 检测 | 状态 | 详情 |
|---|---|---|
| extreme_metrics | ❌ SUSPECT | annualized_returns=0.6132 > 0.5 |
| unrealistic_drawdown | ✅ OK | — |
| nav_jumps | ✅ OK | — |
| turnover_sanity | ⚠️ WARN | turnover=97.44 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |