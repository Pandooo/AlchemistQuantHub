# FACTOR_REPORT — XLSTM_FVAE_COMBINED / single

> 因子名: xLSTM-FactorVAE多频率合成因子
> 回测分支: single
> 分类: other  频率: D  作者: panyue
> 区间: 2018-01-01 ~ 2020-12-31  rebalance_period=21
> 方向: G20=多头, G1=空头; processed_score 高分做多; long-short=G20 - G1
> 样本过滤: exclude_untradeable=True, exclude_st=True, exclude_suspended=True, min_listing_days=60

## §1 核心指标

| 指标 | 值 |
|---|---:|
| 多头累计收益 | +0.2145 |
| 多头相对收益 | +0.2867 |
| 多头年化收益 | +0.0695 |
| 多头相对年化收益 | +0.0910 |
| 最大回撤 | -0.3365 |
| Sharpe | +0.3823 |
| Calmar | +0.2065 |
| IC | +0.1501 |
| ICIR | +5.7921 |
| 覆盖率 | 1.0000 |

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
