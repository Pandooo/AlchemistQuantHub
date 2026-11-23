# FACTOR_REPORT — MIN_IRET_STD_AVE / single

> 因子名: 分钟特质收益标准差
> 回测分支: single
> 分类: volatility  频率: D  作者: panyue
> 区间: 2020-01-02 ~ 2026-10-30  rebalance_period=21
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=None

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.6032 |
| 多头相对收益 | +0.4799 |
| 多头年化收益 | +0.0747 |
| 多头相对年化收益 | +0.0616 |
| 最大回撤 | -0.2293 |
| Sharpe | +0.5132 |
| Calmar | +0.3255 |
| IC | +0.0934 |
| ICIR | +1.7832 |
| 覆盖率 | 0.9885 |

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
