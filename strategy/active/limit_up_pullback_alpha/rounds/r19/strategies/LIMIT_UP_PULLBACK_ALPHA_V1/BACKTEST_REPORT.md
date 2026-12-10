# Backtest Report — LIMIT_UP_PULLBACK_ALPHA_V1

- 生成时间: 2026-05-25T09:34:41

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.6983 |
| 年化收益 annualized_return | -0.2207 |
| 年化波动 annualized_vol | 0.2175 |
| Sharpe (NavFrame) | -1.0147 |
| Calmar | -0.2998 |
| 最大回撤 max_drawdown | -0.7362 |
| Turnover | 503.8139 |
| 成交笔数 | 1613 |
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
| turnover_sanity | ⚠️ WARN | turnover=503.81 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |