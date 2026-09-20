# FACTOR_REPORT — GF_TIME_CLOSE_MINUS_OPEN_SHARE / single

> 因子名: GF_TIME_CLOSE_MINUS_OPEN_SHARE
> 回测分支: single
> 分类: -  频率: -  作者: -
> 区间: 2020-01-02 ~ 2026-03-31  rebalance_period=21
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=365

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.7484 |
| 多头相对收益 | +0.2100 |
| 多头年化收益 | +0.0977 |
| 多头相对年化收益 | +0.0323 |
| 最大回撤 | -0.2919 |
| Sharpe | +0.5941 |
| Calmar | +0.3348 |
| IC | +0.0395 |
| ICIR | +1.0947 |
| 覆盖率 | 0.9974 |

## §2 标准诊断

- 标准 summary / summary_by_year / leakage_audit 已生成。
- 结果锚点、业务解释和 SUSPECT 复核由 align/standard 基于标准产物执行。

## §3 前视/时序审计

- leakage_audit: PASS
- findings: 0

## §4 charts

- charts/long_nav.png
- charts/short_nav.png
- charts/long_short_nav.png
- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/annual_table_actual.png
- charts/annual_table_diff.png
- charts/annual_heatmap.png
- charts/funnel.png
- charts/factor_distribution.png
- charts/autocorrelation.png
