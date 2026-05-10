# 报告内容规范

## 报告必含内容

每份 BACKTEST_REPORT.md **必须** 包含以下内容:

### 1. 结果汇总表
与 SPEC "回测区间与预期" 对照:

```markdown
| 指标 | 本次值 | SPEC 预期 | 论文值 | 状态 |
|------|--------|---------|--------|------|
```

### 2. 净值回撤图（必须嵌入）
调用 `quant_core.report.blocks.equity.equity_chart()` + `quant_core.report.blocks.equity.drawdown_chart()`
- 保存到 `charts/equity_drawdown.png` 和 `charts/drawdown.png`
- 报告中必须嵌入图表引用

### 3. 全周期统计表
调用 `quant_core.report.blocks.stats.cumulative_stats_table()`
- 包含: 年化收益、最大回撤、Sharpe、Calmar、年化波动率、Sortino、最大回撤时长

### 4. 分年度统计表
调用 `quant_core.report.blocks.stats.annual_stats_table()`
- 每年: 年化收益、最大回撤、Sharpe

### 5. Checkpoint 汇总

### 6. 输出文件清单
列出本轮生成的所有数据文件及其行数/大小，便于审查完整性：
```markdown
| 文件 | 状态 | 行数/大小 |
|------|------|-----------|
| equity.csv | OK | 2,520 行 |
| metrics.json | OK | 14 字段 |
| annual_stats.csv | OK | 10 年 |
| turnover.csv | OK | 500 行 |
| position_summary.csv | OK | 500 行 |
| ic_series.csv | OK | 120 期 (因子策略) |
| group_equity.csv | OK | 2,520x10 (因子策略) |
| factor_stats.json | OK | 10 字段 (因子策略) |
| signal.csv | N/A | (非择时策略) |
| position.csv | N/A | (非择时策略) |
```

## 报告积木推荐组合（可选追加）

参考 `templates/block_presets.yaml`:
- **因子策略**: + group_equity + ls_equity + cumulative_ic + rebalance_returns
- **单品种策略**: + equity_with_position + rolling_mdd
- **参数研究**: + param_heatmap + param_sensitivity_line
- **诊断附加**: + equity_continuity_check + coverage_chart + audit_summary

用户随时可以要求增减组件。
