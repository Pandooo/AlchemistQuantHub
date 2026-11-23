# FACTOR_REPORT — XYHF10_L2_CANCEL_QUANTILE_RESID_CORR / single

> 因子名: 撤单上下分位残差相关
> 回测分支: single
> 分类: liquidity  频率: D  作者: panyue
> 区间: 2021-08-05 ~ 2026-10-22  rebalance_period=1
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=None

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.1057 |
| 多头相对收益 | +0.2333 |
| 多头年化收益 | +0.0203 |
| 多头相对年化收益 | +0.0428 |
| 最大回撤 | -0.3659 |
| Sharpe | +0.2017 |
| Calmar | +0.0555 |
| IC | +0.0524 |
| ICIR | +7.0130 |
| 覆盖率 | 0.9989 |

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
