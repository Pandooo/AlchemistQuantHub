# FACTOR_REPORT — COMPOSITE_CSP

> 因子名: 复合K线形态选股因子
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2014-01-01 ~ 2024-07-01
> 调仓日数: 127  universe: 5524

## §1 核心指标 (h=20d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0795 |
| 年化 IC_IR | +3.8942 |
| 多空总收益 | +29.1925 |
| 多空年化 | +0.4022 |
| 多空 Sharpe | +2.7019 |
| 多空最大回撤 | -0.0700 |
| 多空 Calmar | +5.7467 |
| 多头年化超额 | - |
| 覆盖率 | 0.6461 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 20 | +0.0795 | +3.8942 | +3.8942 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 20 | +1.0000 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

ℹ️ **参考信息** — 5 项 high-IC 因子常态超阈值, 不影响 standard 入库 gate.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.954 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 4 项软提示 (high-IC 常态超阈值, 可覆盖):
  - rank_icir=3.8942 超过软阈值 2.5 (超出 56%)
  - ls_annual=0.4022 超过软阈值 0.25 (超出 61%)
  - ls_calmar=5.7467 超过软阈值 3.0 (超出 92%)
  - ic_cumulative_slope=0.9537 超过软阈值 0.5 (超出 91%)

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对100%, 中间100%)
- ✅ **分组方向**: G1=0.15, G10=5.31

> **gate**: 仅含软提示 (参考信息), 不阻止 standard 入库.


### 前视/时序审计

- leakage_audit: PASS
- findings: 0

## §5 charts

- charts/cumulative_ic.png
- charts/groups_nav.png
- charts/long_short_nav.png
- charts/long_benchmark_excess_nav.png
- charts/group_return_bar.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
