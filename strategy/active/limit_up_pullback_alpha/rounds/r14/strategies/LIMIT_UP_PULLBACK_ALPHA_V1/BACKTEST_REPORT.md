# Backtest Report — LIMIT_UP_PULLBACK_ALPHA_V1

- 生成时间: 2026-05-24T22:41:23

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.5703 |
| 年化收益 annualized_return | -0.1612 |
| 年化波动 annualized_vol | 0.2301 |
| Sharpe (NavFrame) | -0.7006 |
| Calmar | -0.2594 |
| 最大回撤 max_drawdown | -0.6215 |
| Turnover | 1109.8589 |
| 成交笔数 | 3626 |
| Portfolio 行数 | 1212 |

## 图表

![NAV](charts/nav.png)

![Drawdown](charts/drawdown.png)

![Annual Heatmap](charts/annual_heatmap.png)


## 业务嗅探

ℹ️ WARN — 不阻止 standard, 但建议关注

| 检测 | 状态 | 详情 |
|---|---|---|
| extreme_metrics | ✅ OK | — |
| unrealistic_drawdown | ✅ OK | — |
| nav_jumps | ✅ OK | — |
| turnover_sanity | ⚠️ WARN | turnover=1109.86 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |