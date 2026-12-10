# Backtest Report — FMT_H3_N5_IC_CI_W12_C3_FW_V2

- 生成时间: 2026-06-12T21:34:47

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.0938 |
| 年化收益 annualized_return | 0.0082 |
| 年化波动 annualized_vol | 0.2116 |
| Sharpe (NavFrame) | 0.0386 |
| Calmar | 0.0142 |
| 最大回撤 max_drawdown | -0.5744 |
| Turnover | 132.6028 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | -0.0153 |
| 成交笔数 | 55549 |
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
| turnover_sanity | ⚠️ WARN | turnover=132.60 > 50 (高频策略需另接 1m frequency) |
| trade_count | ⚠️ WARN | trades=55549 > 50000 (高频策略需另接 1m frequency) |