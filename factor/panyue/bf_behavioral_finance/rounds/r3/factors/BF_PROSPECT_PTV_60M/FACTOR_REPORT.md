# FACTOR_REPORT — BF_PROSPECT_PTV_60M

> 因子名: 月频PTV_60M
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4937

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0413 |
| 年化 IC_IR | -1.5867 |
| 多空总收益 | -0.8912 |
| 多空年化 | -0.1560 |
| 多空 Sharpe | -1.2211 |
| 多空最大回撤 | -0.9142 |
| 多空 Calmar | -0.1706 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6240 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0413 | -1.5867 | -1.5867 |
| 63 | -0.0575 | -1.1753 | -1.1753 |
| 126 | -0.0716 | -0.9869 | -0.9869 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9273 |
| 63 | -0.8667 |
| 126 | -0.8061 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

✅ 全部检查通过, 无异常.

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对89%, 中间100%)
- ✅ **分组方向**: G1=5.12, G10=0.67
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.495
- ✅ **极端指标回检**: 所有指标在合理范围内


## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
