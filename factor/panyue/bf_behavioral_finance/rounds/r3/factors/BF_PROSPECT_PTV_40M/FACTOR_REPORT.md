# FACTOR_REPORT — BF_PROSPECT_PTV_40M

> 因子名: 月频PTV_40M
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2010-01-01 ~ 2023-01-31
> 调仓日数: 157  universe: 4934

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | -0.0526 |
| 年化 IC_IR | -1.8564 |
| 多空总收益 | -0.9496 |
| 多空年化 | -0.2041 |
| 多空 Sharpe | -1.6004 |
| 多空最大回撤 | -0.9512 |
| 多空 Calmar | -0.2146 |
| 多头年化超额 | +nan |
| 覆盖率 | 0.6224 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | -0.0526 | -1.8564 | -1.8564 |
| 63 | -0.0737 | -1.4484 | -1.4484 |
| 126 | -0.0921 | -1.2538 | -1.2538 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | -0.9273 |
| 63 | -0.7818 |
| 126 | -0.7818 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

ℹ️ **参考信息** — 2 项 high-IC 因子常态超阈值, 不影响 standard 入库 gate.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=-0.631 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 1 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ic_cumulative_slope=0.6314 超过软阈值 0.5 (超出 26%)

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对89%, 中间100%)
- ✅ **分组方向**: G1=5.64, G10=0.34

> **gate**: 仅含软提示 (参考信息), 不阻止 standard 入库.

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
