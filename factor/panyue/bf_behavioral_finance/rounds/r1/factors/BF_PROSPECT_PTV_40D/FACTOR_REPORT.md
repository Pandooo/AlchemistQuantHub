# FACTOR_REPORT — BF_PROSPECT_PTV_40D

> 因子名: 日频PTV_40D
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4976

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0305 |
| 年化 IC_IR | -0.6287 |
| 多空总收益 | -0.8263 |
| 多空年化 | -0.1252 |
| 多空 Sharpe | -0.4953 |
| 多空最大回撤 | -0.8263 |
| 多空 Calmar | -0.1516 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6251 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0305 | -0.6287 | -0.6287 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9273 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: G1-G2跳跃异常 (倍数=4.3x)

### 通过检查

- ✅ **分组方向**: G1=4.80, G10=1.84
- ✅ **累计IC斜率**: 累计IC年化斜率=-0.366
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
