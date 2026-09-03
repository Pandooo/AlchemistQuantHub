# FACTOR_REPORT — PT_STYLE_RESIDUAL_RETURN / single

> 因子名: 风格残差收益
> 回测分支: single
> 分类: momentum  频率: D  作者: panyue
> 区间: 2018-01-02 ~ 2026-06-02  rebalance_period=20
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=False, exclude_st=True, exclude_suspended=True, min_listing_days=120

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | -0.4580 |
| 多头相对收益 | -0.5926 |
| 多头年化收益 | -0.0729 |
| 多头相对年化收益 | -0.1051 |
| 最大回撤 | -0.7035 |
| Sharpe | -0.1393 |
| Calmar | -0.1037 |
| IC | +0.0157 |
| ICIR | +0.6815 |
| 覆盖率 | 0.9957 |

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
