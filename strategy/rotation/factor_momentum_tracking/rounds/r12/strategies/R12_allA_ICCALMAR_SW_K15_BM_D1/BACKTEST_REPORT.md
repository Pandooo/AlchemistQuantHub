# Backtest Report — R12_allA_ICCALMAR_SW_K15_BM_D1

- 生成时间: 2026-06-17T20:24:41

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 12.5765 |
| 年化收益 annualized_return | 0.5244 |
| 年化波动 annualized_vol | 0.2678 |
| Sharpe (NavFrame) | 1.9580 |
| Calmar | 1.4088 |
| 最大回撤 max_drawdown | -0.3722 |
| Turnover | 95.4684 |
| 基准年化 benchmark_annualized_return | 0.0504 |
| 超额年化 excess_annualized_return | 0.4513 |
| 成交笔数 | 21010 |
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

**⚠️ SUSPECT 触发 — 阻止 standard 入库, 必须排查上游或显式覆盖**

| 检测 | 状态 | 详情 |
|---|---|---|
| extreme_metrics | ❌ SUSPECT | annualized_returns=0.5240 > 0.5 |
| unrealistic_drawdown | ✅ OK | — |
| nav_jumps | ✅ OK | — |
| turnover_sanity | ⚠️ WARN | turnover=95.47 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |