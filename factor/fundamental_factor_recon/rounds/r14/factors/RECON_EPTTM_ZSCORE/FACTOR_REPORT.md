# FACTOR_REPORT — RECON_EPTTM_ZSCORE / single

> 因子名: 回归重构EPTTM滚动ZScore
> 回测分支: single
> 分类: value  频率: M  作者: panyue
> 区间: 2010-01-01 ~ 2023-12-31  rebalance_period=20
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=False, exclude_st=True, exclude_suspended=True, min_listing_days=60

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +2.2123 |
| 多头相对收益 | +1.2515 |
| 多头年化收益 | +0.0914 |
| 多头相对年化收益 | +0.0627 |
| 最大回撤 | -0.4165 |
| Sharpe | +0.4649 |
| Calmar | +0.2194 |
| IC | +0.0516 |
| ICIR | +2.6336 |
| 覆盖率 | 0.0462 |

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
- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/annual_table_actual.png
- charts/annual_table_diff.png
- charts/annual_heatmap.png
- charts/funnel.png
- charts/factor_distribution.png
- charts/autocorrelation.png
