# FACTOR_REPORT — DER_STAGE_TWO_LEAVE_RATIO / single

> 因子名: 通联 DER STAGE_TWO_LEAVE_RATIO
> 回测分支: single
> 分类: liquidity  频率: D  作者: panyue
> 区间: 2020-01-02 ~ 2026-10-30  rebalance_period=21
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=None

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +1.2001 |
| 多头相对收益 | +1.0310 |
| 多头年化收益 | +0.1278 |
| 多头相对年化收益 | +0.1141 |
| 最大回撤 | -0.3164 |
| Sharpe | +0.6480 |
| Calmar | +0.4040 |
| IC | +0.0019 |
| ICIR | +0.3028 |
| 覆盖率 | 0.9693 |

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
