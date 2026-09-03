# FACTOR_REPORT — BF_ANCHOR_LONG_3Y

> 因子名: 长期成长因子3
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4606

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0028 |
| 年化 IC_IR | +0.1232 |
| 多空总收益 | -0.0543 |
| 多空年化 | -0.0043 |
| 多空 Sharpe | +0.0163 |
| 多空最大回撤 | -0.3231 |
| 多空 Calmar | -0.0132 |
| 多头年化超额 | +0.0345 |
| 覆盖率 | 0.6019 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0028 | +0.1232 | +0.1232 |
| 63 | -0.0134 | -0.3153 | -0.3153 |
| 126 | -0.0405 | -0.7248 | -0.7248 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.3455 |
| 63 | -0.9515 |
| 126 | -0.9515 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组方向**: G1=3.74, G10=4.14 — 方向倒转, 检查因子方向或前视偏差

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对67%, 中间71%)
- ✅ **累计IC斜率**: 累计IC年化斜率=0.034
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
