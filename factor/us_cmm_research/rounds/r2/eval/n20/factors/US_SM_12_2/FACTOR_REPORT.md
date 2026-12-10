# FACTOR_REPORT — US_SM_12_2 / single

> 因子名: 标准动量12-2(美股·与CMM同池同窗)
> 回测分支: single
> 分类: momentum  频率: M  作者: panyue
> 区间: 2009-12-31 ~ 2026-08-25  rebalance_period=21
> 方向: G20=多头, G1=空头; processed_score 高分做多; long-short=G20 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=False, exclude_suspended=False, min_listing_days=None

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +6.9096 |
| 多头相对收益 | -0.2935 |
| 多头年化收益 | +0.1326 |
| 多头相对年化收益 | -0.0207 |
| 最大回撤 | -0.4689 |
| Sharpe | +0.5749 |
| Calmar | +0.2827 |
| IC | +0.0463 |
| ICIR | +1.2675 |
| 覆盖率 | 0.0426 |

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
