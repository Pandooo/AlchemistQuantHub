# FACTOR_REPORT — ABCM_ALPHA_D1

> 因子名: ABCM数据集1 Alpha
> 分类: other  频率: 2W  作者: panyue
> 版本: 1.0.1
> 区间: 2017-01-01 ~ 2024-09-30
> 调仓日数: 189  universe: 5531

## §1 核心指标 (h=10d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.0623 |
| 年化 IC_IR | +2.3586 |
| 多空总收益 | +182.6174 |
| 多空年化 | +1.0038 |
| 多空 Sharpe | +2.9556 |
| 多空最大回撤 | -0.1709 |
| 多空 Calmar | +5.8726 |
| 多头年化超额 | - |
| 覆盖率 | 0.9948 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 10 | +0.0623 | +2.3586 | +2.3586 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 10 | +0.9865 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 1 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **极端指标回检**: 发现 1 项硬异常 (实质 bug 信号):
  - ls_annual=1.0038 超过硬阈值 0.8 (超出 25%)
另含 2 项软提示.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=0.748 — 超过阈值 0.5, 疑似前视虚高

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对84%, 中间82%)
- ✅ **分组方向**: G1=0.05, G20=13.34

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
