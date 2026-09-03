# FACTOR_REPORT — BBC_W12_INT_TFD / single

> 因子名: 注销回购强度门槛现金流除PB意图口径
> 回测分支: single
> 分类: other  频率: D  作者: panyue
> 区间: 2020-01-01 ~ 2026-06-08  rebalance_period=20
> 方向: G5=多头, G1=空头; processed_score 高分做多; long-short=G5 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=60

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +2.3813 |
| 多头相对收益 | +0.6021 |
| 多头年化收益 | +0.2224 |
| 多头相对年化收益 | +0.0808 |
| 最大回撤 | -0.2221 |
| Sharpe | +1.0413 |
| Calmar | +1.0011 |
| IC | +0.0766 |
| ICIR | +1.7336 |
| 覆盖率 | 0.0987 |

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
