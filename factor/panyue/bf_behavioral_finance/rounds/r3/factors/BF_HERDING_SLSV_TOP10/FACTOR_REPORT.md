# FACTOR_REPORT — BF_HERDING_SLSV_TOP10

> 因子名: SLSV_top10
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4212

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0070 |
| 年化 IC_IR | -0.2695 |
| 多空总收益 | -0.8789 |
| 多空年化 | -0.1490 |
| 多空 Sharpe | -0.4128 |
| 多空最大回撤 | -0.9074 |
| 多空 Calmar | -0.1642 |
| 多头年化超额 | -0.2798 |
| 覆盖率 | 0.5974 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0070 | -0.2695 | -0.2695 |
| 63 | -0.0162 | -0.3494 | -0.3494 |
| 126 | -0.0284 | -0.4069 | -0.4069 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9152 |
| 63 | -0.7818 |
| 126 | -0.5394 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (44%)

### 通过检查

- ✅ **分组方向**: G1=2.82, G10=1.02
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.084
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
