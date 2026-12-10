# FACTOR_REPORT — RECON_QUART_SP

> 因子名: 回归重构单季SP
> 分类: value  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-12-31
> 调仓日数: 168  universe: 5199

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0503 |
| 年化 IC_IR | +1.4433 |
| 多空总收益 | +54.2365 |
| 多空年化 | +0.3318 |
| 多空 Sharpe | +2.0765 |
| 多空最大回撤 | -0.1477 |
| 多空 Calmar | +2.2473 |
| 多头年化超额 | +0.2018 |
| 覆盖率 | 1.0000 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0503 | +1.4433 | +1.4433 |
| 63 | +0.0819 | +1.4592 | +1.4592 |
| 126 | +0.0975 | +1.2620 | +1.2620 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.6848 |
| 63 | +0.9515 |
| 126 | +0.9273 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (22%)
- **分组方向**: G1=0.22, G10=16.06 — 方向倒转, 检查因子方向或前视偏差

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.603 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 2 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ls_annual=0.3318 超过软阈值 0.25 (超出 33%)
  - ic_cumulative_slope=0.6032 超过软阈值 0.5 (超出 21%)

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
