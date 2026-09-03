# Backtest Report — STD_FACTOR_CALMAR_LONG_HS300_V1

- 生成时间: 2026-06-02T20:02:59

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.1303 |
| 年化收益 annualized_return | 0.0154 |
| 年化波动 annualized_vol | 0.2014 |
| Sharpe (NavFrame) | 0.0767 |
| Calmar | 0.0434 |
| 最大回撤 max_drawdown | -0.3557 |
| Turnover | 66.5913 |
| 成交笔数 | 4880 |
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
| turnover_sanity | ⚠️ WARN | turnover=66.59 > 50 (高频策略需另接 1m frequency) |
| trade_count | ✅ OK | — |