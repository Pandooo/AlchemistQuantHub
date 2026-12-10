# FACTOR_REPORT — RECON_QUART_ROE

> 因子名: 回归重构单季ROE
> 分类: profit  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-12-31
> 调仓日数: 168  universe: 5199

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0377 |
| 年化 IC_IR | +1.1860 |
| 多空总收益 | +7.8179 |
| 多空年化 | +0.1682 |
| 多空 Sharpe | +0.9127 |
| 多空最大回撤 | -0.3956 |
| 多空 Calmar | +0.4252 |
| 多头年化超额 | +0.1758 |
| 覆盖率 | 1.0000 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0377 | +1.1860 | +1.1860 |
| 63 | +0.0289 | +0.5933 | +0.5933 |
| 126 | -0.0054 | -0.0765 | -0.0765 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.8061 |
| 63 | +0.8788 |
| 126 | -0.3576 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (22%)
- **分组方向**: G1=0.90, G10=11.98 — 方向倒转, 检查因子方向或前视偏差

### 通过检查

- ✅ **累计IC斜率**: 累计IC年化斜率=0.452
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
