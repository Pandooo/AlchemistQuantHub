# FACTOR_REPORT — BF_ANCHOR_LONG_1Y

> 因子名: 长期成长因子1
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 5300

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0198 |
| 年化 IC_IR | +0.8682 |
| 多空总收益 | +1.6242 |
| 多空年化 | +0.0765 |
| 多空 Sharpe | +0.7101 |
| 多空最大回撤 | -0.1624 |
| 多空 Calmar | +0.4711 |
| 多头年化超额 | +0.1625 |
| 覆盖率 | 0.6440 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0198 | +0.8682 | +0.8682 |
| 63 | +0.0072 | +0.1947 | +0.1947 |
| 126 | -0.0155 | -0.3258 | -0.3258 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.7333 |
| 63 | +0.2848 |
| 126 | +0.0182 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (33%)
- **分组方向**: G1=3.42, G10=10.06 — 方向倒转, 检查因子方向或前视偏差

### 通过检查

- ✅ **累计IC斜率**: 累计IC年化斜率=0.238
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
