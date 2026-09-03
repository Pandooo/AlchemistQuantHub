# Backtest Report — FMT_H3_N3_IC_NV_W12_C6_FW_V2

- 生成时间: 2026-06-12T21:11:48

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.0385 |
| 年化收益 annualized_return | -0.0036 |
| 年化波动 annualized_vol | 0.2216 |
| Sharpe (NavFrame) | -0.0161 |
| Calmar | -0.0069 |
| 最大回撤 max_drawdown | -0.5176 |
| Turnover | 172.9305 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | -0.0268 |
| 成交笔数 | 37456 |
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
| turnover_sanity | ⚠️ WARN | turnover=172.93 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |