# FACTOR_REPORT — BBC_W12_FACT_TFD / single

> 因子名: 注销回购强度门槛现金流除PB
> 回测分支: single
> 分类: other  频率: D  作者: panyue
> 区间: 2020-01-01 ~ 2026-06-08  rebalance_period=20
> 方向: G5=多头, G1=空头; processed_score 高分做多; long-short=G5 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=60

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +1.2082 |
| 多头相对收益 | -0.1033 |
| 多头年化收益 | +0.1395 |
| 多头相对年化收益 | -0.0178 |
| 最大回撤 | -0.3218 |
| Sharpe | +0.7093 |
| Calmar | +0.4334 |
| IC | +0.0347 |
| ICIR | +0.7646 |
| 覆盖率 | 0.0947 |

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
