# FACTOR_REPORT — BF_HERDING_SLSV_TOP100

> 因子名: SLSV_top100
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4825

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0069 |
| 年化 IC_IR | -0.2417 |
| 多空总收益 | -0.8342 |
| 多空年化 | -0.1283 |
| 多空 Sharpe | -0.7810 |
| 多空最大回撤 | -0.8281 |
| 多空 Calmar | -0.1550 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6184 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0069 | -0.2417 | -0.2417 |
| 63 | -0.0186 | -0.3580 | -0.3580 |
| 126 | -0.0382 | -0.4721 | -0.4721 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.8303 |
| 63 | -0.7939 |
| 126 | -0.8182 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

✅ 全部检查通过, 无异常.

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对67%, 中间57%)
- ✅ **分组方向**: G1=3.50, G10=0.74
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.083
- ✅ **极端指标回检**: 所有指标在合理范围内


## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
