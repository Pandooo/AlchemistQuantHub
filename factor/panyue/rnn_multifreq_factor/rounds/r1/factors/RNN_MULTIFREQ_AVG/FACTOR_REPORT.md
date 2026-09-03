# FACTOR_REPORT — RNN_MULTIFREQ_AVG

> 因子名: RNN多频率等权合成
> 分类: other  频率: D  作者: panyue
> 版本: 0.1.0
> 区间: 2017-01-03 ~ 2023-04-28
> 调仓日数: 154  universe: 5505

## §1 核心指标 (h=10d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.1386 |
| 年化 IC_IR | +7.1728 |
| 多空总收益 | +2998.0151 |
| 多空年化 | +2.7065 |
| 多空 Sharpe | +5.8538 |
| 多空最大回撤 | -0.0646 |
| 多空 Calmar | +41.9279 |
| 多头年化超额 | - |
| 覆盖率 | 0.8845 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 10 | +0.1386 | +7.1728 | +7.1728 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 10 | +0.9955 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 3 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **极端指标回检**: 发现 3 项硬异常 (实质 bug 信号):
  - rank_icir=7.1728 超过硬阈值 7.0 (超出 2%)
  - ls_annual=2.7065 超过硬阈值 0.8 (超出 238%)
  - ls_calmar=41.9279 超过硬阈值 8.0 (超出 424%)
另含 3 项软提示.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=1.663 — 超过阈值 0.5, 疑似前视虚高

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对84%, 中间82%)
- ✅ **分组方向**: G1=0.01, G20=46.03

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
