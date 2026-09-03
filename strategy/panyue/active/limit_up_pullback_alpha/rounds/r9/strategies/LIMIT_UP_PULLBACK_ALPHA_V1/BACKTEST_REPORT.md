# Backtest Report — LIMIT_UP_PULLBACK_ALPHA_V1

- 生成时间: 2026-05-24T20:55:02

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.7193 |
| 年化收益 annualized_return | -0.2323 |
| 年化波动 annualized_vol | 0.1945 |
| Sharpe (NavFrame) | -1.1944 |
| Calmar | -0.3230 |
| 最大回撤 max_drawdown | -0.7193 |
| Turnover | 1124.6826 |
| 成交笔数 | 3079 |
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
| turnover_sanity | ⚠️ WARN | turnover=1124.68 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |