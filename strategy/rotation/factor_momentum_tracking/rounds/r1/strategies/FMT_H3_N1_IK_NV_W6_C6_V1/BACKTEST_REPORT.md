# Backtest Report — FMT_H3_N1_IK_NV_W6_C6_V1

- 生成时间: 2026-06-12T16:19:49

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.4227 |
| 年化收益 annualized_return | -0.0486 |
| 年化波动 annualized_vol | 0.2342 |
| Sharpe (NavFrame) | -0.2076 |
| Calmar | -0.0747 |
| 最大回撤 max_drawdown | -0.6513 |
| Turnover | 212.3828 |
| 基准年化 benchmark_annualized_return | 0.0239 |
| 超额年化 excess_annualized_return | -0.0708 |
| 成交笔数 | 15380 |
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
| turnover_sanity | ⚠️ WARN | turnover=212.38 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |