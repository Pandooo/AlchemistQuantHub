# FACTOR_REPORT — XYHF10_CMP_ALL_PAPER_L2 / single

> 因子名: 合成·原文 11 因子 + L2 10 因子
> 回测分支: single
> 分类: liquidity  频率: D  作者: panyue
> 区间: 2021-08-05 ~ 2026-07-08  rebalance_period=20
> 方向: G10=多头, G1=空头; processed_score 高分做多; long-short=G10 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=None

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.5116 |
| 多头相对收益 | +0.4114 |
| 多头年化收益 | +0.0914 |
| 多头相对年化收益 | +0.0757 |
| 最大回撤 | -0.2535 |
| Sharpe | +0.5587 |
| Calmar | +0.3608 |
| IC | +0.0897 |
| ICIR | +1.8315 |
| 覆盖率 | 0.9997 |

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
