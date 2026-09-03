# FACTOR_REPORT — ABCM_ALPHA_D2

> 因子名: ABCM数据集2 Alpha
> 分类: other  频率: 2W  作者: panyue
> 版本: 1.0.1
> 区间: 2017-01-01 ~ 2024-09-30
> 调仓日数: 189  universe: 5531

## §1 核心指标 (h=10d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0327 |
| 年化 IC_IR | +0.9589 |
| 多空总收益 | +0.3642 |
| 多空年化 | +0.0423 |
| 多空 Sharpe | +0.2898 |
| 多空最大回撤 | -0.4016 |
| 多空 Calmar | +0.1053 |
| 多头年化超额 | - |
| 覆盖率 | 0.9953 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 10 | +0.0327 | +0.9589 | +0.9589 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 10 | +0.8902 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 0 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **分组单调性**: 整体单调性差 (53%); G1-G2跳跃异常 (倍数=-3.4x)

### 通过检查

- ✅ **分组方向**: G1=0.81, G20=1.72
- ✅ **累计IC斜率**: 累计IC年化斜率=0.393
- ✅ **极端指标回检**: 所有指标在合理范围内

> **gate**: 含硬异常时 `factor-standard` 拒绝入库; 必须先排查代码 (calc / Dependency / 上游 quant_core) 是否引入偏差.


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
