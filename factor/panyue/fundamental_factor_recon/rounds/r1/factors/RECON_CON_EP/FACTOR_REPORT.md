# FACTOR_REPORT — RECON_CON_EP

> 因子名: 回归重构一致预期EP
> 分类: value  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-12-31
> 调仓日数: 168  universe: 5201

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0344 |
| 年化 IC_IR | +1.4436 |
| 多空总收益 | +3.3794 |
| 多空年化 | +0.1113 |
| 多空 Sharpe | +0.7253 |
| 多空最大回撤 | -0.1879 |
| 多空 Calmar | +0.5920 |
| 多头年化超额 | +0.1511 |
| 覆盖率 | 1.0000 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0344 | +1.4436 | +1.4436 |
| 63 | +0.0374 | +0.9152 | +0.9152 |
| 126 | +0.0397 | +0.6710 | +0.6710 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.9152 |
| 63 | +0.6000 |
| 126 | +0.5515 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (22%)
- **分组方向**: G1=1.95, G10=9.53 — 方向倒转, 检查因子方向或前视偏差

### 通过检查

- ✅ **累计IC斜率**: 累计IC年化斜率=0.412
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
