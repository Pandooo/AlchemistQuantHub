# FACTOR_REPORT — BF_PROSPECT_PTV_40D

> 因子名: 日频PTV_40D
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4974

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0321 |
| 年化 IC_IR | -0.6875 |
| 多空总收益 | -0.8497 |
| 多空年化 | -0.1349 |
| 多空 Sharpe | -0.5823 |
| 多空最大回撤 | -0.8580 |
| 多空 Calmar | -0.1572 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6132 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0321 | -0.6875 | -0.6875 |
| 63 | +0.0003 | +0.0042 | +0.0042 |
| 126 | +0.0239 | +0.2887 | +0.2887 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9758 |
| 63 | +0.1515 |
| 126 | +0.4667 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: G1-G2跳跃异常 (倍数=3.7x)

### 通过检查

- ✅ **分组方向**: G1=5.17, G10=1.61
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.386
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
