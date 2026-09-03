# FACTOR_REPORT — RNN_MULTIFREQ_AVG

> 因子名: RNN多频率等权合成
> 分类: other  频率: D  作者: panyue
> 版本: 0.1.0
> 区间: 2017-01-03 ~ 2023-04-28
> 调仓日数: 154  universe: 5531

## §1 核心指标 (h=10d)

| 指标 | 值 |
|---|---|
| IC 均值 | +0.1219 |
| 年化 IC_IR | +6.3760 |
| 多空总收益 | +1146.3578 |
| 多空年化 | +2.1672 |
| 多空 Sharpe | +5.2216 |
| 多空最大回撤 | -0.0914 |
| 多空 Calmar | +23.7142 |
| 多头年化超额 | - |
| 覆盖率 | 0.8807 |

## §2 各 horizon IC

| h | IC 均值 | IC IR | 年化 IC_IR |
|---|---|---|---|
| 10 | +0.1219 | +6.3760 | +6.3760 |

## §3 分组单调性

| h | monotonicity |
|---|---|
| 10 | +0.9910 |

## §4 业务嗅探

## 业务嗅探 (post_backtest 自动)

❌ **硬异常触发** — 2 项实质 bug 信号, **必须**修代码或证伪后才能 override.

### 硬异常 (HARD — 实质 bug 信号, 不可直接覆盖)

- **极端指标回检**: 发现 2 项硬异常 (实质 bug 信号):
  - ls_annual=2.1672 超过硬阈值 0.8 (超出 171%)
  - ls_calmar=23.7142 超过硬阈值 8.0 (超出 196%)
另含 4 项软提示.

### 参考信息 (SOFT — high-IC 因子常态, 不影响 gate)

- **累计IC斜率**: 累计IC年化斜率=1.463 — 超过阈值 0.5, 疑似前视虚高

### 通过检查

- ✅ **分组单调性**: 分组单调性良好 (逐对84%, 中间82%)
- ✅ **分组方向**: G1=0.01, G20=17.94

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
- charts/training_loss.png
- charts/annual_heatmap.png
- charts/factor_distribution.png
- charts/coverage_series.png
