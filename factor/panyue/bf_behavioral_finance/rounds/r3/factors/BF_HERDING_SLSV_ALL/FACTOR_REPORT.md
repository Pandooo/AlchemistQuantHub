# FACTOR_REPORT — BF_HERDING_SLSV_ALL

> 因子名: SLSV_all
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4854

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0087 |
| 年化 IC_IR | -0.3114 |
| 多空总收益 | -0.7460 |
| 多空年化 | -0.0995 |
| 多空 Sharpe | -0.5913 |
| 多空最大回撤 | -0.7999 |
| 多空 Calmar | -0.1243 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6119 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0087 | -0.3114 | -0.3114 |
| 63 | -0.0227 | -0.4417 | -0.4417 |
| 126 | -0.0416 | -0.5221 | -0.5221 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9394 |
| 63 | -0.9758 |
| 126 | -0.9879 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

✅ 全部检查通过, 无异常.

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对89%, 中间86%)
- ✅ **分组方向**: G1=3.69, G10=1.16
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.104
- ✅ **极端指标回检**: 所有指标在合理范围内


## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
