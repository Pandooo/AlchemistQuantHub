# FACTOR_REPORT — BF_ANCHOR_SHORT_TSRANK

> 因子名: 短期成长因子2
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 5270

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0553 |
| 年化 IC_IR | +2.4860 |
| 多空总收益 | -0.6622 |
| 多空年化 | -0.0796 |
| 多空 Sharpe | -0.1399 |
| 多空最大回撤 | -0.8270 |
| 多空 Calmar | -0.0962 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6324 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0553 | +2.4860 | +2.4860 |
| 63 | +0.0714 | +2.1075 | +2.1075 |
| 126 | +0.0700 | +1.5513 | +1.5513 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.0729 |
| 63 | +0.1945 |
| 126 | +0.2553 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (22%); G1-G2跳跃异常 (倍数=-8.0x)
- **分组方向**: G1=0.99, G10=1.00 — 方向倒转, 检查因子方向或前视偏差

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.664 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 1 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ic_cumulative_slope=0.6638 超过软阈值 0.5 (超出 33%)

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
