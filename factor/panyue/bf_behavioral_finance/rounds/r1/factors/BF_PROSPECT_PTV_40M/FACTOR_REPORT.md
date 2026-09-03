# FACTOR_REPORT — BF_PROSPECT_PTV_40M

> 因子名: 月频PTV_40M
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4941

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0532 |
| 年化 IC_IR | -1.8460 |
| 多空总收益 | -0.9443 |
| 多空年化 | -0.1980 |
| 多空 Sharpe | -1.4670 |
| 多空最大回撤 | -0.9462 |
| 多空 Calmar | -0.2093 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6240 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0532 | -1.8460 | -1.8460 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9273 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: G1-G2跳跃异常 (倍数=-3.2x)

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=-0.638 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 1 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ic_cumulative_slope=0.6381 超过软阈值 0.5 (超出 28%)

### 通过检查

- ✅ **分组方向**: G1=5.29, G10=0.37

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
