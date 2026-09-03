# FACTOR_REPORT — BF_ANCHOR_CAF_BP

> 因子名: CAF_BP
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 13  universe: 4383

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0429 |
| 年化 IC_IR | +1.2499 |
| 多空总收益 | +0.0807 |
| 多空年化 | +0.0742 |
| 多空 Sharpe | +0.6340 |
| 多空最大回撤 | -0.0876 |
| 多空 Calmar | +0.8475 |
| 多头年化超额 | +0.0224 |
| 覆盖率 | 0.6860 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0429 | +1.2499 | +1.2499 |
| 63 | +0.0585 | +1.1563 | +1.1563 |
| 126 | +0.0639 | +1.0229 | +1.0229 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +0.7333 |
| 63 | +0.9152 |
| 126 | +0.6970 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (44%)
- **分组方向**: G1=0.64, G10=0.71 — 方向倒转, 检查因子方向或前视偏差

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.515 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 1 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ic_cumulative_slope=0.5147 超过软阈值 0.5 (超出 3%)

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
