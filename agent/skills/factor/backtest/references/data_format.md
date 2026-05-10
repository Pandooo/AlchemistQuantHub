# 数据文件格式规范

## 因子因子文件（strategy_type == "factor"）

**`factor.parquet`** — 全量因子值
- 列：`date`（索引）、`symbol`、`factor_value`（宽表：index=date，columns=symbol）
- 来源：回测中实际使用的完整因子 DataFrame

**`nav.csv`** — 多头/空头/多空三类净值（含费用和不含费用）
```csv
date,long_gross,long_net,short_gross,short_net,ls_gross,ls_net
2014-01-02,1.0000,1.0000,1.0000,1.0000,1.0000,1.0000
2014-01-03,1.0023,1.0019,0.9988,0.9984,1.0011,1.0003
```
- `long_gross/net`：纯多头净值（不含/含费用），起始=1.0
- `short_gross/net`：纯空头净值（不含/含费用），起始=1.0
- `ls_gross/net`：多空对冲净值（不含/含费用），起始=1.0
- 来源：最高组 = 多头，最低组 = 空头，ls = long_net - short_net + 1

**`groups_5.csv`** — 5分组 net nav（扣费后）
```csv
date,G1,G2,G3,G4,G5
2014-01-02,1.0,1.0,1.0,1.0,1.0
```
- G1 = 最低组（空头），G5 = 最高组（多头），净值起始=1.0，扣费后

**`groups_10.csv`** — 10分组 net nav（格式同上，G1–G10）

**`groups_20.csv`** — 20分组 net nav（格式同上，G1–G20）

**`ic_series.csv`** — IC 时序（每调仓期一行）
```csv
date,ic,rank_ic
2014-01-02,0.08,0.12
2014-02-03,0.05,0.09
```
- `ic`：因子值与下期收益的 Pearson 相关系数
- `rank_ic`：Spearman 秩相关系数
- 来源：对 `SignalFrame.data` 和 forward return 逐截面计算

**`statistic_by_year.csv`** — 分年度统计
```csv
year,total_ret,max_dd,sharp,carlmar,ann_vol,rank_ic,rank_icir,win_rate
2014,0.2904,-0.0315,4.43,9.21,0.0655,0.09,1.12,0.72
2015,0.4738,-0.0790,2.95,6.00,0.1606,0.07,0.88,0.58
```
- 所有数值为小数（非百分比字符串）
- `win_rate`：当年月度正收益比例

**`statistic_all.csv`** — 全回测区间统计（单行）
```csv
ann_ret,total_ret,max_dd,sharp,carlmar,n_years,ann_vol,rank_ic,rank_icir,win_rate
0.1500,3.2800,-0.0400,1.88,3.75,10.5,0.0800,0.09,1.12,0.72
```
- 单行数据，无索引

**`period_returns.csv`** — 每个调仓周期的收益率
```csv
date,long_ret,short_ret,ls_ret
2014-01-31,0.0234,-0.0156,0.0390
2014-02-28,0.0189,-0.0203,0.0392
```
- `date`：每期调仓结束日（如月频则为月末）
- `long_ret`：多头组当期收益率（净）
- `short_ret`：空头组当期收益率（净）
- `ls_ret`：多空对冲当期收益率

**`factor_ic_stats.json`** — 因子 IC 统计汇总
```json
{
  "ic_mean": 0.06,
  "ic_std": 0.08,
  "icir": 0.75,
  "rank_ic_mean": 0.09,
  "rank_icir": 1.12,
  "ic_positive_rate": 0.68,
  "top_group_ann_ret": 0.32,
  "bottom_group_ann_ret": 0.05,
  "long_short_ann_ret": 0.27,
  "monotonicity_score": 0.85
}
```
- `ic_positive_rate`：IC > 0 的比例
- `monotonicity_score`：分组终值单调性得分（Spearman rho between group_id and final_nav）
- `top/bottom_group_ann_ret`：最高/最低组年化收益

---

## 通用扩展文件（所有因子类型）

> 以下文件为 Web 图表平台（模拟组合评价框架）提供数据支撑。新回测轮次必须输出。

**`position_weights.parquet`** — 每调仓期持仓权重明细
- 宽表格式：index=date（调仓日），columns=symbol，values=权重
- 仅保存调仓日快照（非日频展开），控制文件大小
- 来源：`PositionFrame.weights`
```python
# 示例：月频调仓因子，约 150 行 x 200 列
position.weights.to_parquet(round_dir / "position_weights.parquet")
```

**`benchmark_nav.csv`** — 基准净值序列
```csv
date,benchmark_code,nav
2014-01-02,000300.SH,1.0000
2014-01-03,000300.SH,0.9985
```
- `benchmark_code`：SPEC 中指定的基准代码
- `nav`：收盘价归一化为起始=1.0 的净值序列
- 日期范围与 nav.csv 对齐
- 来源：从 `.data/raw/` 中对应指数行情数据集加载后归一化（具体路径从 `.data/raw/README.md` 查找）

**`daily_returns.csv`** — 日度收益率分解
```csv
date,long_ret,benchmark_ret,excess_ret
2014-01-03,0.0023,-0.0015,0.0038
2014-01-06,-0.0010,0.0020,-0.0030
```
- `long_ret`：多头组合日收益率（来自 nav.csv 的 long_net.pct_change()）
- `benchmark_ret`：基准日收益率
- `excess_ret`：超额日收益率（long_ret - benchmark_ret）
- 用途：超额收益图、风险跟踪图、胜率统计等 Web 图表的基础数据

---

## 列名标准化规则

| 场景 | 标准格式 | 不再允许的旧格式 |
|------|---------|----------------|
| 分组净值列名 | `G1, G2, ..., GN` | `1, 2, ..., 10` |
| 净值文件名 | `nav.csv` | `equity.csv`, `group_nav.csv` |
| 分组净值文件名 | `groups_N.csv` | `group_equity.csv`, `group_nav.csv` |
| 日期列 | `date`，格式 `YYYY-MM-DD` | `dt`, `trade_date` |

> 旧格式因子的 Web 图表通过 source_code 中的兼容层适配，不要求回溯重跑。

---

## 因子模型（择时）文件（strategy_type == "timing"）

**`nav.csv`** — 多头/空头/多空三类净值（格式同因子因子）
```csv
date,long_gross,long_net,short_gross,short_net,ls_gross,ls_net
2014-01-02,1.0000,1.0000,1.0000,1.0000,1.0000,1.0000
```

**`statistic_by_year.csv`** — 分年度统计
```csv
year,total_ret,max_dd,sharp,carlmar,ann_vol,rank_ic,rank_icir,win_rate
2014,0.2904,-0.0315,4.43,9.21,0.0655,,, 0.72
```
- `rank_ic` / `rank_icir`：择时因子无因子IC，留空

**`statistic_all.csv`** — 全回测区间统计
```csv
ann_ret,total_ret,max_dd,sharp,carlmar,n_years,ann_vol,rank_ic,rank_icir,win_rate
0.1500,3.2800,-0.0400,1.88,3.75,10.5,0.0800,,,0.72
```
- `rank_ic` / `rank_icir`：择时因子留空

**`turnover.csv`** — 每期换手率
```csv
date,turnover
2014-01-02,0.00
2014-02-03,0.45
```
- 来源：`PositionFrame.turnover()`

**`position_summary.csv`** — 持仓集中度摘要
```csv
date,n_positions,top1_weight,top5_weight,gross_exposure,net_exposure
2014-01-02,50,0.08,0.25,1.00,0.12
```
- `n_positions`：当期持仓品种数
- `gross_exposure`：权重绝对值之和
- `net_exposure`：权重代数和（多-空）
- 来源：从 `PositionFrame.weights` 逐行计算

**`signal.csv`** — 历史信号值
```csv
date,signal
2012-01-04,0.8
2012-01-05,-0.3
```
- 单品种因子：单列 `signal`
- 多品种因子：每品种一列 `date,AG,AU,CU`
- 来源：`SignalFrame.data`

---

## 通用文件

**`_metadata.json`** — 轮次元数据
```json
{
  "round": 1,
  "created_at": "2026-03-25T10:00:00",
  "spec_version": "v1.0",
  "strategy_type": "factor",
  "benchmark_code": "000300.SH",
  "rebalance_freq": "monthly",
  "backtest_start": "2014-01-01",
  "backtest_end": "2024-12-31",
  "phases": {"debug": true, "backtest": true}
}
```
- `strategy_type`：`"factor"` | `"timing"` — Web 仪表板据此决定显示哪些条件图表
- `benchmark_code`：回测使用的基准代码（与 SPEC 一致）
- `rebalance_freq`：调仓频率 `"daily"` | `"weekly"` | `"monthly"`
- `backtest_start`：回测起始日期（`YYYY-MM-DD`），从 SPEC.md `回测起止` 字段提取
- `backtest_end`：回测结束日期（`YYYY-MM-DD`），从 SPEC.md `回测起止` 字段提取

### 股票池扩展字段

`_metadata.json` 可包含因子的样本池信息和预计算池数据：
```json
{
  "spec_universe": "ALL",
  "spec_universe_desc": "全A（剔除ST、上市不足120交易日）",
  "pools": {
    "available": ["000300.SH", "000016.SH", "000905.SH", "000906.SH"],
    "computed_at": "2026-04-13T10:00:00"
  }
}
```
- `spec_universe`：SPEC 中定义的默认样本池。`ALL` 表示全 A，也可以是指数代码（如 `000300.SH`）。根路径下的 `groups_10.csv` 对应此池的数据。
- `spec_universe_desc`：人类可读的样本池描述（从 SPEC 参数词汇表 `universe` 行提取）
- `pools.available`：已预计算的子池代码列表，对应 `pools/{code}/` 子目录
- `pools.computed_at`：预计算时间戳

Web 因子评价框架的股票池 Tab 根据 `pools/` 子目录读取对应池的 `groups_10.csv` 和 `ic_series.csv`。如果某池无预计算数据，对应 Tab 将显示错误提示而非降级为全 A 数据。

### 多子因子模式扩展字段

当 SPEC 声明 `因子模式: 多因子` 或 `因子模式: 多因子` 时，`_metadata.json` 额外包含：

```json
{
  "strategy_mode": "multi_factor",
  "sub_names": ["Money_Flow", "RSI", "BIAS", "Elder"],
  "representative": "Money_Flow"
}
```

| 字段 | 多因子 | 多因子 | 说明 |
|------|--------|--------|------|
| `strategy_mode` | `"multi_factor"` | `"multi_strategy"` | 模式标识 |
| `sub_names` | 因子名列表 | 因子名列表 | 与子目录名一一对应 |
| `representative` | 最优因子名 | 最优因子名 | 通常选 Sharpe/ICIR 最优，用于默认展示 |

> 兼容: 旧字段 `multi_factor`/`factors`/`representative_factor` 仍可被读取，新回测使用上述统一字段。

**`factor_performance.csv`** — 多因子汇总统计
```csv
factor,IC_mean_%,IC_std_%,IR,IC_IR_annual,win_rate_%,ls_ann_ret_%,ls_sharpe,ls_max_dd_%,ls_calmar,n_periods,n_stocks_avg
Money_Flow,-6.97,9.62,0.72,2.51,76.36,27.92,2.50,-12.86,2.17,166,2567
RSI,-6.34,8.48,0.75,2.59,80.61,11.85,1.11,-21.65,0.55,166,2592
```
- 每行一个因子，汇总该因子的 IC/IR/多空收益等核心指标
- 与 `factors/{name}/factor_ic_stats.json` 数据一致，但提供跨因子对比视图

**`strategy_performance.csv`** — 多因子汇总统计
```csv
strategy,strategy_type,ann_ret,max_dd,sharpe,calmar,ann_vol,win_rate,n_years
momentum,factor,0.1823,-0.0912,1.88,2.00,0.0970,0.65,10.5
mean_revert,timing,0.1245,-0.0678,1.52,1.84,0.0819,0.58,10.5
```
- 每行一个子因子，`strategy_type` 标识该子因子是因子型还是择时型
- 因子型子因子额外列: `rank_ic`, `rank_icir`
