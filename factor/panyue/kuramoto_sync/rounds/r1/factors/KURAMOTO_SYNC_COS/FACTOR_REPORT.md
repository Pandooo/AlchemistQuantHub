# FACTOR_REPORT — KURAMOTO_SYNC_COS

> 因子名: Kuramoto截面相位同步因子
> 分类: other  频率: M  作者: panyue
> 版本: 0.1.0
> 区间: 2011-01-01 ~ 2025-12-31
> 调仓日数: 180  universe: 5401

## §1 核心指标 (h=21d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0709 |
| 年化 IC_IR | +2.2636 |
| 多空总收益 | +17.7756 |
| 多空年化 | +0.2159 |
| 多空 Sharpe | +1.4239 |
| 多空最大回撤 | -0.2026 |
| 多空 Calmar | +1.0659 |
| 多头年化超额 | - |
| 覆盖率 | 0.6543 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 21 | +0.0709 | +2.2636 | +2.2636 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 21 | +1.0000 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

ℹ️ **参考信息** — 2 项 high-IC 因子常态超阈值, 不影响 standard 入库 gate.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.851 — 超过阈值 0.5, 疑似前视虚高
- **极端指标回检**: 发现 1 项软提示 (high-IC 常态超阈值, 可覆盖):
  - ic_cumulative_slope=0.8509 超过软阈值 0.5 (超出 70%)

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对100%, 中间100%)
- ✅ **分组方向**: G1=1.90, G10=33.12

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
