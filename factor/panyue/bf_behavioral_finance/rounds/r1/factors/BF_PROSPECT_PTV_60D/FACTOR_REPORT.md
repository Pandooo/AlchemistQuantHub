# FACTOR_REPORT — BF_PROSPECT_PTV_60D

> 因子名: 日频PTV_60D
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4971

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0206 |
| 年化 IC_IR | -0.4184 |
| 多空总收益 | -0.7576 |
| 多空年化 | -0.1027 |
| 多空 Sharpe | -0.3468 |
| 多空最大回撤 | -0.7713 |
| 多空 Calmar | -0.1331 |
| 多头年化超额 | -0.0648 |
| 覆盖率 | 0.6261 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0206 | -0.4184 | -0.4184 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.8788 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: G1-G2跳跃异常 (倍数=4.4x)

### 通过检查

- ✅ **分组方向**: G1=4.07, G10=2.30
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.247
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
