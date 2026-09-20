# FACTOR_REPORT — L2CRD_S510_IMB_N20 / single

> 因子名: 撤单节奏·5/10秒·买卖失衡·20日
> 回测分支: single
> 分类: liquidity  频率: D  作者: panyue
> 区间: 2024-01-02 ~ 2026-03-31  rebalance_period=21
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=365

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.5448 |
| 多头相对收益 | -0.0251 |
| 多头年化收益 | +0.2250 |
| 多头相对年化收益 | -0.0118 |
| 最大回撤 | -0.1919 |
| Sharpe | +0.9507 |
| Calmar | +1.1726 |
| IC | +0.0387 |
| ICIR | +0.9804 |
| 覆盖率 | 0.2276 |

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
