# Backtest Report — STD_FACTOR_CALMAR_LONG_CSI500_V1

- 生成时间: 2026-06-02T21:06:14

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | -0.0654 |
| 年化收益 annualized_return | -0.0084 |
| 年化波动 annualized_vol | 0.2161 |
| Sharpe (NavFrame) | -0.0390 |
| Calmar | -0.0213 |
| 最大回撤 max_drawdown | -0.3962 |
| Turnover | 61.7376 |
| 成交笔数 | 7963 |
| Portfolio 行数 | 2015 |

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
| turnover_sanity | ⚠️ WARN | turnover=61.74 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |