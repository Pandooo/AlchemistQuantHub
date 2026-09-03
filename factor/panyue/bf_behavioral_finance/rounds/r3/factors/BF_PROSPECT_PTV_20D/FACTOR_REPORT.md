# FACTOR_REPORT — BF_PROSPECT_PTV_20D

> 因子名: 日频PTV_20D
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4978

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0332 |
| 年化 IC_IR | -0.7744 |
| 多空总收益 | -0.8413 |
| 多空年化 | -0.1312 |
| 多空 Sharpe | -0.5982 |
| 多空最大回撤 | -0.8496 |
| 多空 Calmar | -0.1545 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6092 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0332 | -0.7744 | -0.7744 |
| 63 | -0.0045 | -0.0708 | -0.0708 |
| 126 | +0.0139 | +0.1779 | +0.1779 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.8788 |
| 63 | -0.0667 |
| 126 | +0.2848 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

✅ 全部检查通过, 无异常.

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对89%, 中间100%)
- ✅ **分组方向**: G1=4.02, G10=1.13
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.398
- ✅ **极端指标回检**: 所有指标在合理范围内


## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
