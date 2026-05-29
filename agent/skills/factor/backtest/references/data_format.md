# 标准 score backtest 数据文件格式

本 reference 描述 `run_factor.py` + `run_backtest.py` 当前产物格式。所有参数口径来自 SPEC.7 `Backtest参数表`。

## Score 阶段

### `score.parquet`

- 宽表: `index=date`, `columns=symbol`, `values=score`
- 写入方: `FactorRunner.run_many`
- 用途: `run_score_backtest` 的输入事实源

### `coverage_series.parquet`

- 单列: `coverage`
- 含义: 每个 score 日期在目标 universe 内的有效因子覆盖率

### `score_params.json`

- 来源: SPEC.7.1 score 参数
- 关键字段: `start`, `end`, `universe`, `ids`, `skip_post`, `close_field`, `adj_factor_field`

## Backtest 阶段

### `summary.parquet`

单行 DataFrame, 至少包含:

- `long_cumulative_return`
- `long_relative_return`
- `long_annualized_return`
- `long_relative_annualized_return`
- `max_drawdown`
- `relative_max_drawdown`
- `sharpe`
- `calmar`
- `long_short_cumulative_return`
- `ic`
- `icir`
- `coverage`
- `n_periods`
- `rebalance_period`

### `summary_by_year.parquet`

分年度 DataFrame, 不包含年化收益统计。主要字段:

- `year`
- `long_cumulative_return`
- `long_relative_return`
- `max_drawdown`
- `relative_max_drawdown`
- `sharpe`
- `ic`
- `icir`
- `coverage`
- `n_periods`

### `group_nav.parquet`

- 宽表: `index=date`, `columns=G1..GN`
- `G1` 为最低分组, `GN` 为最高分组

### `group_summary.parquet`

- `group`
- `final_nav`
- `cumulative_return`
- `annualized_return`

### `long_nav.parquet`

标准列:

- `long_nav`
- `benchmark_nav`
- `long_relative_nav`
- `short_nav`
- `long_short_nav`

### `long_short_returns.parquet`

标准列:

- `long_short_return`

### 诊断类 DataFrame

- `start_offset_long_nav.parquet`: 不同调仓起点的多头净值 (绝对与相对)
- `ic_series.parquet`: IC 序列, 列名形如 `ic_{rebalance_period}d`
- `cumulative_ic.parquet`: 累计 IC
- `coverage.parquet`: 标准覆盖率
- `drawdown.parquet`: 回撤序列
- `barra_correlation.parquet`: Barra 相关性
- `autocorrelation.parquet`: 因子自相关

### `params.json`

`FactorScoreBacktestParams.to_dict()` 的完整落地。`rebalance_period` 是回测窗口事实源。

### `warnings.json`

标准回测过程中的告警。例如基准 matrix 缺失并回退为测试池等权基准。

## 审计与报告

### `factor_quick_check.json`

8 段结构:

- `metadata`
- `params`
- `summary`
- `statistics` (`monotonicity` 为 `group_summary.parquet` 中组别序号 vs 年化收益的 Spearman 相关系数)
- `ic`
- `returns`
- `performance`
- `checks`

### `leakage_audit.json`

score 时序、`entry_lag` 与基础前视风险审计结果。

### `charts/`

图表均由标准 parquet 派生, 不再依赖旧 CSV 命名。
