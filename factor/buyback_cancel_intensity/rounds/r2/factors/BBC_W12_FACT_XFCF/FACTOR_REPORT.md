# FACTOR_REPORT — BBC_W12_FACT_XFCF / single

> 因子名: 注销回购强度乘现金流收益率
> 回测分支: single
> 分类: other  频率: D  作者: panyue
> 区间: 2020-01-01 ~ 2026-06-08  rebalance_period=20
> 方向: G5=多头, G1=空头; processed_score 高分做多; long-short=G5 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=60

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +1.2670 |
| 多头相对收益 | -0.0271 |
| 多头年化收益 | +0.1444 |
| 多头相对年化收益 | -0.0045 |
| 最大回撤 | -0.3006 |
| Sharpe | +0.7645 |
| Calmar | +0.4804 |
| IC | +0.0365 |
| ICIR | +0.8154 |
| 覆盖率 | 0.1498 |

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
