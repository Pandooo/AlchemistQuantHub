# FACTOR_REPORT — RECON_CASH_VAL

> 因子名: 回归重构现金估值
> 分类: value  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-12-31
> 调仓日数: 168  universe: 5199

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0385 |
| 年化 IC_IR | +1.3377 |
| 多空总收益 | +17.9410 |
| 多空年化 | +0.2338 |
| 多空 Sharpe | +1.5678 |
| 多空最大回撤 | -0.1869 |
| 多空 Calmar | +1.2508 |
| 多头年化超额 | +0.1631 |
| 覆盖率 | 1.0000 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0385 | +1.3377 | +1.3377 |
| 63 | +0.0484 | +1.0567 | +1.0567 |
| 126 | +0.0502 | +0.7105 | +0.7105 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.5152 |
| 63 | +0.3697 |
| 126 | +0.3212 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (44%)
- **分组方向**: G1=0.48, G10=10.60 — 方向倒转, 检查因子方向或前视偏差

### 通过检查

- ✅ **累计IC斜率**: 累计IC年化斜率=0.462
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
