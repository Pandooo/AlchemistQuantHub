# Backtest Report — STD_FACTOR_CALMAR_LONG_ALL_V1

- 生成时间: 2026-06-02T20:02:13

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.6660 |
| 年化收益 annualized_return | 0.0659 |
| 年化波动 annualized_vol | 0.2316 |
| Sharpe (NavFrame) | 0.2847 |
| Calmar | 0.1745 |
| 最大回撤 max_drawdown | -0.3779 |
| Turnover | 71.1823 |
| 成交笔数 | 68387 |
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
| turnover_sanity | ⚠️ WARN | turnover=71.18 > 50 (高频策略需另接 1m frequency) |
| trade_count | ⚠️ WARN | trades=68387 > 50000 (高频策略需另接 1m frequency) |