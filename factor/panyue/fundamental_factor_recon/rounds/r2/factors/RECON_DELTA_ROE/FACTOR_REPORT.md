# FACTOR_REPORT — RECON_DELTA_ROE

> 因子名: 回归重构DeltaROE
> 分类: growth  频率: M  作者: panyue
> 区间: 2010-01-01 ~ 2023-12-31  rebalance_period=20

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.7698 |
| 多头相对收益 | +0.9625 |
| 多头年化收益 | +0.0440 |
| 多头相对年化收益 | +0.0522 |
| 最大回撤 | -0.5527 |
| Sharpe | +0.3016 |
| Calmar | +0.0796 |
| IC | +0.0585 |
| ICIR | +2.9177 |
| 覆盖率 | 0.6667 |

## §2 标准诊断

- 标准 summary / summary_by_year / leakage_audit 已生成。
- 结果锚点、业务解释和 SUSPECT 复核由 align/standard 基于标准产物执行。

## §3 前视/时序审计

- leakage_audit: WARN
- findings: 1

## §4 charts

- charts/long_nav.png
- charts/short_nav.png
- charts/long_short_nav.png
- charts/long_benchmark_excess_nav.png
- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/groups_cum.png
- charts/group_return_bar.png
- charts/annual_table_actual.png
- charts/annual_table_diff.png
- charts/annual_heatmap.png
- charts/funnel.png
- charts/factor_distribution.png
- charts/coverage_series.png
