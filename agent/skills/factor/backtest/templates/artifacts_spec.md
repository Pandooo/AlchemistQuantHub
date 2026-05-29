# Backtest 交付产物清单 + 图表规则 + factor_quick_check.json

> 本文档定义 `rounds/r{N}/factors/<FACTOR_CODE>/` 的标准交付清单。参数口径唯一来自 SPEC.7 `Backtest参数表`; `rebalance_period` 是收益评价窗口/持有期。

---

## 1. 单因子目录产物

### 1.1 计算阶段产物

| 产物 | 来源 | 用途 |
|---|---|---|
| `score.parquet` | `run_factor.py` → `FactorRunner.run_many` | 因子值事实源 |
| `coverage_series.parquet` | `run_factor.py` / `run_backtest.py` | score 覆盖率诊断 |
| `score_params.json` | `run_factor.py` | SPEC.7 score 参数落地 |
| `score_summary.json` | `FactorScoreResult.to_summary()` | score 形状与覆盖率摘要 |
| `runtime_inputs.json` | `run_backtest.py` | SPEC.7.4 运行时 / artifact 输入落地 |
| `preprocess_lineage.json` | `run_backtest.py` | factor post_process 与 backtest preprocess 阶段谱系 |

### 1.2 标准 Backtest 产物

| 产物 | 来源 | 用途 |
|---|---|---|
| `summary.parquet` | `run_score_backtest` | 总 summary |
| `summary_by_year.parquet` | `run_score_backtest` | 分年 summary (不含年化收益统计) |
| `group_nav.parquet` | `run_score_backtest` | 合并分组净值 |
| `group_summary.parquet` | `run_score_backtest` | 分组统计 |
| `long_nav.parquet` | `run_score_backtest` | 合并多头、基准、相对、多空净值 |
| `long_short_returns.parquet` | `run_score_backtest` | 合并多空收益 |
| `start_offset_long_nav.parquet` | `run_score_backtest` | 不同起点多头净值 (绝对/相对) |
| `ic_series.parquet` | `run_score_backtest` | IC 序列 |
| `cumulative_ic.parquet` | `run_score_backtest` | 累计 IC |
| `coverage.parquet` | `run_score_backtest` | 因子覆盖率 |
| `drawdown.parquet` | `run_score_backtest` | 最大回撤序列 (绝对/相对/多空) |
| `barra_correlation.parquet` | `run_score_backtest` | Barra 相关性 |
| `autocorrelation.parquet` | `run_score_backtest` | 因子自相关 |
| `params.json` | `FactorScoreBacktestParams.to_dict()` | 标准回测参数 |
| `warnings.json` | `run_score_backtest` | 数据/口径告警 |

### 1.3 审计与报告产物

| 产物 | 来源 | 用途 |
|---|---|---|
| `leakage_audit.json` | `run_backtest.py` / `leakage_audit.py` | score 时序与 entry_lag 审计 |
| `factor_quick_check.json` | `run_backtest.py` | 8 段标准快速检查 |
| `FACTOR_REPORT.md` | `run_backtest.py` | 单因子报告 |
| `charts/*.png` | `quant_core.factor.charts` | 标准图表交付 |

### 1.4 完整目录结构

```text
rounds/r{N}/factors/<FACTOR_CODE>/
├── score.parquet
├── coverage_series.parquet
├── score_params.json
├── score_summary.json
├── runtime_inputs.json
├── preprocess_lineage.json
├── summary.parquet
├── summary_by_year.parquet
├── group_nav.parquet
├── group_summary.parquet
├── long_nav.parquet
├── long_short_returns.parquet
├── start_offset_long_nav.parquet
├── ic_series.parquet
├── cumulative_ic.parquet
├── coverage.parquet
├── drawdown.parquet
├── barra_correlation.parquet
├── autocorrelation.parquet
├── params.json
├── warnings.json
├── leakage_audit.json
├── factor_quick_check.json
├── FACTOR_REPORT.md
└── charts/
    ├── long_nav.png
    ├── short_nav.png
    ├── long_short_nav.png
    ├── long_benchmark_excess_nav.png
    ├── cumulative_ic.png
    ├── groups_nav.png
    ├── groups_cum.png
    ├── group_return_bar.png
    ├── annual_table_actual.png
    ├── annual_table_diff.png
    ├── annual_heatmap.png
    ├── funnel.png
    ├── factor_distribution.png
    └── coverage_series.png
```

### 1.5 多 Factor 横向汇总

`rounds/r{N}/factors/_summary.csv` 由 `run_backtest.py` 生成, 至少包含:

```text
factor_code, origin, ic, icir, long_cumulative_return, long_relative_return,
long_annualized_return, long_relative_annualized_return, max_drawdown,
sharpe, calmar, coverage, suspect, preprocess_duplicate_check
```

---

## 2. 图表渲染规则

`run_score_backtest(..., write_charts=True)` 默认调 `quant_core.factor.charts.render_score_backtest_charts(backtest_dir)` 生成 `charts/*.png`; factor/backtest skill 不再维护脚本层图表包装。

| 图表 | 文件 | 数据源 |
|---|---|---|
| 多头净值 | `charts/long_nav.png` | `long_nav.parquet` |
| 空头净值 | `charts/short_nav.png` | `long_nav.parquet` |
| 多空对比 | `charts/long_short_nav.png` | `long_nav.parquet` / `long_short_returns.parquet` |
| 多头/基准/相对净值 | `charts/long_benchmark_excess_nav.png` | `long_nav.parquet` |
| 累计 IC | `charts/cumulative_ic.png` | `ic_series.parquet` / `cumulative_ic.parquet` |
| N 分组净值 | `charts/groups_nav.png` | `group_nav.parquet` |
| 分组累计收益柱状图 | `charts/groups_cum.png` | `group_nav.parquet` |
| 分组收益柱状图 | `charts/group_return_bar.png` | `group_summary.parquet` |
| 年度实际业绩表 | `charts/annual_table_actual.png` | `long_nav.parquet` |
| 年度差距矩阵 | `charts/annual_table_diff.png` | `long_nav.parquet`; 有 SPEC 年表时用于 actual vs SPEC |
| 月度收益热力 | `charts/annual_heatmap.png` | `long_nav.parquet` |
| 选股漏斗 | `charts/funnel.png` | `score.parquet` 覆盖数 + 分组数 |
| 因子分布 | `charts/factor_distribution.png` | `score.parquet` |
| 覆盖率 | `charts/coverage_series.png` | `coverage.parquet` / `coverage_series.parquet` |

---

## 3. factor_quick_check.json

每个 `factor_quick_check.json` 含 8 段基础结构:

```python
{
  "ok": true,
  "metadata": {...},
  "params": {
    "start_date": "YYYY-MM-DD",
    "end_date": "YYYY-MM-DD",
    "rebalance_period": 10,
    "entry_lag": 1,
    "n_groups": 10,
    "direction": "high",
    "benchmark": "偏股混合基金指数",
    "universe": "all_market"
  },
  "summary": {
    "long_cumulative_return": 0.0,
    "long_relative_return": 0.0,
    "long_annualized_return": 0.0,
    "long_relative_annualized_return": 0.0,
    "max_drawdown": 0.0,
    "sharpe": 0.0,
    "calmar": 0.0,
    "ic": 0.0,
    "icir": 0.0
  },
  "statistics": {
    "monotonicity": 0.0,
    "monotonicity_abs": 0.0,
    "monotonicity_method": "spearman(group_order, annualized_return)",
    ...
  },
  "ic": {...},
  "returns": {...},
  "performance": {...},
  "checks": {
    "leakage_audit_status": "PASS",
    "preprocess_duplicate_check": "PASS",
    "preprocess_duplicates": [],
    "suspect": false,
    "suspect_breaches": []
  }
}
```

---

## 4. round 级进度产物

`rounds/r{N}/progress.jsonl` 由 `run_factor.py` 与 `run_backtest.py` 追加写入:

```json
{"phase":"run_factor","event":"dependency_load_start","factor_code":"MAIN_FACTOR","field":"ricequant_cn_eq_stock_quote_1d_close"}
{"phase":"run_factor","event":"execute_progress","factor_code":"MAIN_FACTOR","done":80,"total":2460,"current_date":"2013-04-22"}
{"phase":"run_factor","event":"factor_start","factor_code":"MAIN_FACTOR"}
{"phase":"run_backtest","event":"factor_done","factor_code":"MAIN_FACTOR","duplicate_check":"PASS"}
```

长任务排障优先读这个文件, 再看终端日志。`run_factor.py --progress-every N` 默认每 20 个 output date 记录一次单 factor 内部进度；超过 2 分钟没有新事件时, 应先确认进程状态或重跑降低 N, 不得基于因子类型猜测。`validate_artifacts.py` 会把缺失的 `progress.jsonl` 视为失败。
