# Backtest Report — PBC_W36Y3_CSI300_V1

- 生成时间: 2026-06-12T09:52:02

## 核心指标

| 指标 | 值 |
|---|---|
| 累计收益 cum_return | 0.0000 |
| 年化收益 annualized_return | 0.0000 |
| 年化波动 annualized_vol | 0.0000 |
| Sharpe (NavFrame) | 0.0000 |
| Calmar | 0.0000 |
| 最大回撤 max_drawdown | 0.0000 |
| Turnover | — |
| 基准年化 benchmark_annualized_return | 0.0208 |
| 超额年化 excess_annualized_return | -0.0203 |
| 成交笔数 | 0 |
| Portfolio 行数 | 1556 |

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
| turnover_sanity | ✅ OK | — |
| trade_count | ⚠️ WARN | 全程零成交 (handle_bar 可能没下单 / universe 缺数据) |