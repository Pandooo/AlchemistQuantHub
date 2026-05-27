# Phase A 产物清单 + 图表规则 + factor_quick_check.json 结构

> 本文档定义 `rounds/r{N}/factors/<FACTOR_CODE>/` 单因子目录的完整产物清单, 图表渲染规则, 以及 `factor_quick_check.json` 的 8 段标准格式. 由 backtest skill §2 引用.

---

## 1. 单因子目录产物

每个 `factors/<FACTOR_CODE>/` 含全套标准文件, 直接对应 `FactorResult` 字段与标准审计组件:

### 1.1 FactorResult 字段 → 落地文件映射

| FactorResult 字段 | 类型 | 落地文件 | 用途 |
|---|---|---|---|
| `factor_values` | pd.DataFrame (date × symbol) | `score.parquet` | 因子值面板; align 锚点对账 + standard 入库源 |
| `forward_returns` | dict[horizon → DataFrame] | `forward_returns_{h}d.parquet` (each horizon) | 各 horizon 远期收益 |
| `ic` | dict[horizon → {ic_series, ic_mean, ic_std, t_stat, n}] | `ic_{h}d.parquet` (each horizon) | IC 时序; align 终态锚点 |
| `groups` | dict[horizon → {group_navs, group_returns, long_short_nav, long_short_returns, monotonicity, spread}] | `groups_{h}d_{group_navs,group_returns,long_short_nav,long_short_returns}.parquet` (each horizon × 4) | 分组净值; 业务嗅探 + align |
| `low_frequency_backtest` | 标准 T+1 低频事件回测结果 | `low_frequency_nav_{h}d.parquet` / `low_frequency_drawdown_{h}d.parquet` / `low_frequency_group_summary_{h}d.csv` / `low_frequency_metrics_{h}d.json` | 多头/基准/超额/多空净值与回撤 |
| `leakage_audit` | 时序/前视审计报告 | `leakage_audit.json` | entry_lag / forward_return 对齐 / 乱序风险 gate |
| `ir` | dict[horizon → float] | 嵌入 `factor_quick_check.json.summary` | IR 各 horizon |
| `annualized_icir` | dict[horizon → float] | 嵌入 `factor_quick_check.json.summary` | ICIR 年化各 horizon |
| `coverage_series` | pd.Series | `coverage_series.parquet` | 每日 universe 覆盖率 |
| `metrics` | dict[str, Any] | 嵌入 `factor_quick_check.json.summary` / `performance` | 综合 metrics dump |
| `cache_paths` | dict[str, str] | 嵌入 `_metadata.json.cache_paths` | cache 路径回写 |
| `run_id` | str | 嵌入 `_metadata.json` | RunRecord 关联 ID |
| `duration_ms` | int | 嵌入 `_metadata.json` | 性能监控 |

### 1.2 完整目录结构

```
rounds/r{N}/factors/<FACTOR_CODE>/
├── score.parquet                              # FactorResult.factor_values
├── forward_returns_{h}d.parquet               # FactorResult.forward_returns 各 horizon
├── ic_{h}d.parquet                            # FactorResult.ic 各 horizon
├── groups_{h}d_group_navs.parquet             # FactorResult.groups[h].group_navs
├── groups_{h}d_group_returns.parquet
├── groups_{h}d_long_short_nav.parquet
├── groups_{h}d_long_short_returns.parquet
├── low_frequency_nav_{h}d.parquet             # T+1 低频多头/基准/超额/多空净值
├── low_frequency_drawdown_{h}d.parquet
├── low_frequency_group_summary_{h}d.csv
├── low_frequency_metrics_{h}d.json
├── leakage_audit.json                         # 前视/时序审计
├── coverage_series.parquet                    # FactorResult.coverage_series
├── factor_quick_check.json                    # 8 段标准产物 (§3)
├── FACTOR_REPORT.md                           # 走 factor_report.md 模板
├── charts/                                    # AAQ 对齐图 + 因子诊断图 (§2)
│   ├── long_nav.png                          # AAQ: 多头净值 + 基准 + 超额 + 回撤
│   ├── short_nav.png                         # AAQ: 空头净值；无空头时输出占位
│   ├── long_short_nav.png                    # AAQ: 多头 / 空头 / 多空 + 回撤
│   ├── funnel.png                            # AAQ: 选股漏斗诊断
│   ├── annual_table_actual.png               # AAQ: 年度实际业绩表
│   ├── annual_table_diff.png                 # AAQ: 实际 vs SPEC 差距矩阵；无 SPEC 年表时展示实际列
│   ├── annual_heatmap.png                    # AAQ: 多头月度收益热力图
│   ├── groups_nav.png                        # 因子附加: 分组净值
│   ├── groups_cum.png                        # 因子附加: 分组累计收益柱状图
│   ├── cumulative_ic.png                     # 因子附加: 累计 IC
│   ├── long_benchmark_excess_nav.png         # AQH legacy alias: 多头/基准/超额
│   ├── group_return_bar.png                  # AQH legacy alias: 分组收益柱状图
│   ├── training_loss.png                     # ML 因子附加: 训练 loss / 验证 IC
│   ├── factor_distribution.png               # AQH 诊断: 因子分布
│   └── coverage_series.png                   # AQH 诊断: 覆盖率
```

### 1.3 多 Factor 横向汇总 (`factors/_summary.csv`)

```
| factor_code | origin | avg_window_ic | annualized_icir | long_short_total_return | ls_sharpe | max_dd | suspect |
| MAIN_FACTOR | research_replication | 0.045 | 0.85 | 1.23 | 1.32 | -0.18 | false |
| NEUT_MAIN   | matrix_derived       | 0.038 | 0.72 | 0.95 | 1.05 | -0.22 | false |
```

按 `origin` 排序后展示, 兼容 research_replication / matrix_derived / self_built.

---

## 2. 图表渲染规则

调 `scripts/charts.py:render_factor_charts(round_dir, factor_code)` 一次性生成 AAQ 对齐图 + 因子诊断图. 仅依赖 matplotlib + pandas + numpy. 缺失上游产物的图静默跳过; standard gate 通过 `validate_artifacts.py` 保证必备图齐全.

| 图表 | 文件 | 数据源 | 渲染函数 |
|---|---|---|---|
| 多头净值 | `charts/long_nav.png` | `score.parquet` + `close_field/adj_factor_field` 日频 matrix; T+1 建仓后持有到下一调仓日, 最后一段用 horizon 截尾 | `combined_nav_chart` |
| 空头净值 | `charts/short_nav.png` | 同上, 底组空头逐日收益; 无数据输出占位 | `short_nav_chart` |
| 多空对比 | `charts/long_short_nav.png` | 同上, 顶组多头 - 底组收益的日度多空净值 | `portfolio_long_short_nav_chart` |
| 选股漏斗 | `charts/funnel.png` | `score.parquet` 覆盖数 + 分组数估算 | `funnel_chart` |
| 年度实际业绩表 | `charts/annual_table_actual.png` | 日度多头净值派生年度统计 | `annual_table_actual_chart` |
| 年度差距矩阵 | `charts/annual_table_diff.png` | 年度统计; 有 SPEC 年表时用于 actual vs SPEC | `annual_table_diff_chart` |
| 月度收益热力 | `charts/annual_heatmap.png` | 日度多头净值收益率; fallback 分组顶组 | `annual_heatmap_from_returns` |
| 累计 IC | `charts/cumulative_ic.png` | `ic_{h}d.parquet` 累计 IC + mean IC / 年化 ICIR | `cumulative_ic_chart` |
| N 分组净值 | `charts/groups_nav.png` | 日度分组净值 (RdYlGn 渐变 + G_top 回撤副图) | `groups_nav_chart` |
| 分组累计收益柱状图 | `charts/groups_cum.png` | 日度分组净值终值 - 1 | `groups_cumulative_bar` |
| 多头/基准/超额净值 | `charts/long_benchmark_excess_nav.png` | 日度多头/等权基准/超额净值 | `combined_nav_chart` |
| 分组收益柱状图 | `charts/group_return_bar.png` | `low_frequency_group_summary_{h}d.csv` | `group_return_bar_chart` |
| 训练 loss 曲线 | `charts/training_loss.png` | `logs/rnn_train_metrics.jsonl`; 按 factor_code 过滤 dataset/mode, seed 均值后绘制 train_loss_mean + val_ic | `training_loss_chart` |
| 因子分布 | `charts/factor_distribution.png` | `score.parquet` 末截面 hist + 时序 mean/std | `factor_distribution_chart` |
| 覆盖率 | `charts/coverage_series.png` | `coverage_series.parquet` 覆盖率 + 60% 阈值线 | `coverage_series_chart` |

CLI: `python scripts/charts.py <round_dir> <FACTOR_CODE>`.

charts.py 兼容新命名 (`ic_{h}d.parquet`, `groups_{h}d_group_navs.parquet`) 和旧命名 (`ic.parquet`, `groups_10.parquet`).

---

## 3. factor_quick_check.json — 8 段标准化产物 + 低频扩展

每个 `factors/<FACTOR_CODE>/factor_quick_check.json` 含 8 段基础结构, 另含 `standard_low_frequency` 低频扩展, 供 align / standard 消费. 字段 `metadata.origin` 区分 research_replication / matrix_derived / self_built.

```python
{
  "ok": True,
  "metadata": {                          # ① factor_cls 8 字段 + origin
    "factor_code": "...", "factor_name": "...", "category": "...",
    "version": "...", "market": "...", "frequency": "...",
    "author": "...", "description": "...",
    "origin": "research_replication | matrix_derived | self_built",
  },
  "params": {                            # ② 回测参数
    "pool": "HS300", "start_date": "2014-01-01", "end_date": "2024-12-31",
    "horizons": [10], "entry_lag": 1, "n_groups": 20,
    "close_field": "ricequant_cn_eq_stock_quote_1d_close",
    "adj_factor_field": "ricequant_cn_eq_stock_quote_1d_adj_factor",
    "universe_size": 300, "date_count": 2671,
  },
  "summary": {                           # ③ 核心指标聚合 (★ standard 入库门槛)
    "coverage": 0.96, "missing_rate": 0.04,
    "factor_min": -1.5, "factor_max": 1.8, "factor_mean": 0.02,
    "avg_window_ic": {"21d": 0.012, "63d": 0.028, "126d": 0.045},
    "icir_window": {"21d": 0.3, "63d": 0.6, "126d": 0.85},
    "annualized_icir": {"21d": 4.7, "63d": 4.2, "126d": 3.5},
    "long_short_total_return": 1.23,
    "long_short_annualized_return": 0.082,
    "long_short_sharpe": 1.32,
    "long_short_max_drawdown": -0.18,
    "long_short_calmar": 0.45,
    "long_annualized_excess": 0.067,
    "long_annualized_return": 0.12,
    "benchmark_annualized_return": 0.05,
    "long_excess_max_drawdown": -0.10,
  },
  "standard_low_frequency": {             # 低频 T+1 标准评价
    "10d": {
      "horizon": 10, "entry_lag": 1, "n_periods": 132,
      "long_annualized_return": 0.12,
      "benchmark_annualized_return": 0.05,
      "long_excess_annualized_return": 0.07,
      "long_excess_max_drawdown": -0.10,
    }
  },
  "statistics": {                        # ④ 因子值分布统计
    "histogram": {"bins": [...], "counts": [...]},
    "coverage_series": {"dates": [...], "values": [...]},
    "latest_distribution": {"top": [(sym, value), ...], "bottom": [...]},
    "monotonicity": {"21d": 0.92, "63d": 0.87, "126d": 0.78},
  },
  "ic": {                                # ⑤ IC 详细 (默认 horizon)
    "horizon": 21, "label": "21日窗口",
    "series": {"dates": [...], "values": [...], "cumulative": [...]},
    "t_stat": 2.8, "p_value": 0.005, "n_periods": 132,
  },
  "returns": {                           # ⑥ 分组净值
    "group_nav_{h}d": {"dates": [...], "groups_nav": [[...], ...]},
  },
  "performance": {                       # ⑦ 分组性能矩阵
    "group_{h}d": [{"group": "Q1", "ann_return": 0.18, "sharpe": 1.2, "max_dd": -0.15, "calmar": 1.2}, ...],
  },
  "checks": {                            # ⑧ 校验 + suspect 标记
    "syntax": "passed", "template": "passed", "shape": "passed",
    "correlation_with_reference_value": null,
    "leakage_audit_status": "PASS",
    "leakage_findings": [],
    "suspect": false,
    "suspect_breaches": [],
  }
}
```

---

## 4. 业务嗅探 (sanity_check)

`agent/skills/factor/backtest/scripts/sanity_check.py` 提供 4 嗅探函数:

| 函数 | 检测 | 触发 |
|---|---|---|
| `check_group_monotonicity` | 分组净值单调性 / 中间组紊乱 / G1-G2 跳跃 | pairwise<60% / 中间<40% / jump>3× → WARN |
| `check_group_direction` | G1 是否最优组 | 方向倒转 → WARN |
| `check_ic_cumulative_slope` | 累计 IC 年化斜率 | >0.50/年 → SUSPECT |
| `check_extreme_metrics` | rank_ic / ICIR / Sharpe / Calmar / 年化超阈值 | 任一 → SUSPECT |

**SUSPECT 阈值** (A 股因子策略经验):

| 指标 | 阈值 | 依据 |
|---|---|---|
| rank_ic_mean | >0.10 | 典型好因子 0.03-0.08 |
| rank_icir | >2.5 | 非高频几乎不可能 |
| ls_annual | >0.25 | 月频截面天花板 |
| ls_sharpe / ls_calmar | >3.0 | 同上 |
| long_annual | >0.30 | 超全市场均值+30% |
| ic_cumulative_slope | >0.50 | 正常组 ~0.3 |

**origin 差异化**: matrix_derived 因子可放宽 ls_annual / ls_sharpe 阈值 (通常不直接做策略, 高 spread 是预期的极端股票放大).

**SUSPECT gate**: 任一 FACTOR_REPORT 含 SUSPECT → round `_metadata.json.backtest_suspect = true` → `/auto-factor-replicate:standard` 入库前必须排查或显式覆盖.

---

## 5. Phase B 策略复现产物 (可选, 仅 strategy.py 存在时)

### 5.1 单策略目录结构

```
rounds/r{N}/strategies/<STRATEGY_CODE>/
├── _backtest_config.json       # 回测参数 (从 SPEC §4 + 构造参数)
├── nav.parquet                 # NavFrame 序列化 (含 nav / benchmark_nav)
├── portfolio.parquet           # BacktestResult.portfolio 时序
├── positions.parquet           # BacktestResult.positions 持仓快照
├── trades.parquet              # BacktestResult.trades 交易记录
├── strategy_quick_check.json   # 策略 8 字段标准产物 (5.3)
├── statistic_all.csv           # 全区间统计
├── statistic_by_year.csv       # 分年度统计
├── BACKTEST_REPORT.md          # 单策略报告
└── charts/                     # 4 图
    ├── nav_drawdown.png
    ├── position_change.png
    ├── monthly_heatmap.png
    └── cumulative_excess.png
```

### 5.2 BacktestResult 字段 → 落地映射

`BacktestResult` 含 6 大字段, 全部落地:

| BacktestResult 字段 | 类型 | 落地文件 |
|---|---|---|
| `nav` | NavFrame (`nav: Series` + `benchmark_nav: Series` + `annualizer: int`) | `nav.parquet` |
| `portfolio` | pd.DataFrame (date × {cash, market_value, total_value, ...}) | `portfolio.parquet` |
| `summary` | dict[str, Any] (RQAlpha 原生 summary) | 嵌入 `strategy_quick_check.json.summary` |
| `positions` | pd.DataFrame (date × symbol × qty/weight) | `positions.parquet` |
| `trades` | pd.DataFrame (datetime × symbol × side × qty × price × cost) | `trades.parquet` |
| `raw` | dict[str, Any] | 嵌入 `strategy_quick_check.json.raw_metadata` |

**NavFrame 计算属性** (`summary()` 调用产生): annualized_return / annualized_vol / sharpe / calmar / max_drawdown / drawdown / returns / cum_return.

### 5.3 strategy_quick_check.json — 策略 8 段标准产物

每个 `strategies/<STRATEGY_CODE>/strategy_quick_check.json` 含 8 段:

```python
{
  "ok": True,
  "metadata": {                          # ① strategy_cls 元数据
    "strategy_code": "TopK_Equal", "based_on_factor": "MAIN_FACTOR",
    "tags": {"category": "factor_replication", "is_temporary": True},
  },
  "params": {                            # ② 回测参数
    "start_date": "...", "end_date": "...", "benchmark": "000300.XSHG",
    "initial_cash": 1000000, "frequency": "1d",
    "commission_mult": 1.0, "tax_mult": 1.0, "stock_t1": True,
    "universe_size": ..., "trading_days": ...,
  },
  "summary": {                           # ③ NAV 核心指标 (全区间)
    "total_return": ..., "annualized_return": ...,
    "annualized_vol": ..., "sharpe": ..., "calmar": ...,
    "max_drawdown": ..., "max_drawdown_duration_days": ...,
    "win_rate_daily": ..., "win_rate_monthly": ...,
    "vs_benchmark": {
      "alpha_annualized": ..., "beta": ...,
      "information_ratio": ..., "tracking_error": ...,
      "excess_return": ..., "excess_max_drawdown": ...,
    },
  },
  "statistics": {                        # ④ 时序统计
    "nav_series": {"dates": [...], "strategy": [...], "benchmark": [...]},
    "drawdown_series": {"dates": [...], "values": [...]},
    "returns_distribution": {"bins": [...], "counts": [...]},
    "monthly_returns_matrix": {"year_month": [...], "strategy": [...], "benchmark": [...]},
  },
  "trading": {                           # ⑤ 调仓与交易
    "rebalance_count": ..., "avg_holding_days": ...,
    "turnover_annualized": ..., "turnover_per_rebalance": ...,
    "total_commission": ..., "total_tax": ..., "total_slippage": ...,
    "buy_trades": ..., "sell_trades": ...,
  },
  "positions": {                         # ⑥ 持仓特征
    "avg_holdings": ..., "max_holdings": ..., "min_holdings": ...,
    "concentration_top10_pct": ..., "concentration_top20_pct": ...,
    "industry_distribution": {...},
    "market_cap_quintile": {...},
  },
  "performance": {                       # ⑦ 分时期表现
    "by_year": [{"year": 2014, "return": ..., "sharpe": ..., "max_dd": ..., "win_rate": ...}, ...],
    "by_month": [...],
    "rolling_sharpe_252d": {"dates": [...], "values": [...]},
  },
  "checks": {                            # ⑧ 校验
    "shape": "passed", "no_lookahead": "passed",
    "cash_balance_check": "passed",
    "anomalies": [],
  }
}
```

### 5.4 多策略横向汇总 (`strategies/_summary.csv`)

```
| strategy_code  | based_on_factor | annual_return | sharpe | max_dd | calmar | win_rate | turnover | alpha  | ir   |
| TopK_Equal     | MAIN_FACTOR     | 0.18          | 1.32   | -0.15  | 1.20   | 0.56     | 0.45     | 0.067  | 0.85 |
| Q5_Q1          | MAIN_FACTOR     | 0.12          | 1.08   | -0.18  | 0.67   | 0.52     | 0.62     | 0.045  | 0.62 |
```
