# FACTOR_REPORT — L2CRF_ALLINT_IMB_N5 / single

> 因子名: 撤单成交·10秒内全部整数秒·成交买卖失衡·5日
> 回测分支: single
> 分类: liquidity  频率: D  作者: panyue
> 区间: 2023-01-03 ~ 2026-03-31  rebalance_period=5
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=365

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | -0.3863 |
| 多头相对收益 | -0.3454 |
| 多头年化收益 | -0.1456 |
| 多头相对年化收益 | -0.1276 |
| 最大回撤 | -0.5359 |
| Sharpe | -0.6890 |
| Calmar | -0.2717 |
| IC | +0.0037 |
| ICIR | +0.3283 |
| 覆盖率 | 0.6795 |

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
