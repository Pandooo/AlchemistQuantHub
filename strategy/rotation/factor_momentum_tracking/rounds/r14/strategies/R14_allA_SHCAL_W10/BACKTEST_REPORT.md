# Backtest Report — R14_allA_SHCAL_W10

- 生成时间: 2026-06-19T08:30:04

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 15.3407 |
| 年化收益 annualized_return | 0.5703 |
| 年化波动 annualized_vol | 0.2686 |
| Sharpe (NavFrame) | 2.1236 |
| Calmar | 1.5238 |
| 最大回撤 max_drawdown | -0.3743 |
| Turnover | 86.3508 |
| 基准年化 benchmark_annualized_return | 0.0553 |
| 超额年化 excess_annualized_return | 0.4880 |
| 成交笔数 | 18650 |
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
| extreme_metrics | ❌ SUSPECT | annualized_returns=0.5699 > 0.5 |
| unrealistic_drawdown | ✅ OK | — |
| nav_jumps | ✅ OK | — |
| turnover_sanity | ⚠️ WARN | turnover=86.35 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |