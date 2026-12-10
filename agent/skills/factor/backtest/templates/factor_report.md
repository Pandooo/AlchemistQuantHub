# {FACTOR_CODE} — 因子值标准回测报告

> round: r{N} | factor_name: {FACTOR_NAME} | category: {CATEGORY} | version: {VERSION}
> universe: {UNIVERSE} | frequency: {FREQUENCY} | 区间: {START} ~ {END}
> rebalance_period: {REBALANCE_PERIOD} | entry_lag: {ENTRY_LAG} | n_groups: {N_GROUPS}

---

## §1 核心指标

| 指标 | 本次值 | SPEC 锚点 | 偏差 | 状态 |
|---|---:|---:|---:|---|
| 多头累计收益 | {long_cumulative_return} | {spec_long_cum} | {diff_long_cum} | {status_long_cum} |
| 多头相对收益 | {long_relative_return} | {spec_long_rel} | {diff_long_rel} | {status_long_rel} |
| 多头年化收益 | {long_annualized_return} | {spec_long_ann} | {diff_long_ann} | {status_long_ann} |
| 多头相对年化收益 | {long_relative_annualized_return} | {spec_long_rel_ann} | {diff_long_rel_ann} | {status_long_rel_ann} |
| 最大回撤 | {max_drawdown} | {spec_max_dd} | {diff_dd} | {status_dd} |
| Sharpe | {sharpe} | {spec_sharpe} | {diff_sharpe} | {status_sharpe} |
| Calmar | {calmar} | {spec_calmar} | {diff_calmar} | {status_calmar} |
| IC | {ic} | {spec_ic} | {diff_ic} | {status_ic} |
| ICIR | {icir} | {spec_icir} | {diff_icir} | {status_icir} |
| 覆盖率 | {coverage} | {spec_coverage} | {diff_coverage} | {status_coverage} |

> 状态: PASS / WARN / FAIL。align(full) 会基于 SPEC.8 锚点重新审计。

---

## §2 标准产物索引

| 产物 | 文件 |
|---|---|
| 总 summary | `summary.parquet` |
| 分年 summary | `summary_by_year.parquet` |
| 分组净值 | `group_nav.parquet` |
| 分组统计 | `group_summary.parquet` |
| 多头/基准/相对/多空净值 | `long_nav.parquet` |
| 多空收益 | `long_short_returns.parquet` |
| 不同起点净值 | `start_offset_long_nav.parquet` |
| IC 序列 | `ic_series.parquet` |
| 累计 IC | `cumulative_ic.parquet` |
| 覆盖率 | `coverage.parquet` |
| 回撤 | `drawdown.parquet` |
| Barra 相关性 | `barra_correlation.parquet` |
| 自相关 | `autocorrelation.parquet` |

---

## §3 业务嗅探

{SANITY_SECTION}

---

## §4 前视/时序审计

- leakage_audit: {LEAKAGE_STATUS}
- findings: {LEAKAGE_FINDINGS}

---

## §5 charts 索引

- ![long_nav](charts/long_nav.png)
- ![short_nav](charts/short_nav.png)
- ![long_short_nav](charts/long_short_nav.png)
- ![cumulative_ic](charts/cumulative_ic.png)
- ![groups_nav](charts/groups_nav.png)
- ![annual_table_actual](charts/annual_table_actual.png)
- ![annual_table_diff](charts/annual_table_diff.png)
- ![annual_heatmap](charts/annual_heatmap.png)
- ![factor_distribution](charts/factor_distribution.png)
- ![funnel](charts/funnel.png)
- ![autocorrelation](charts/autocorrelation.png)

---

## §6 下一步路由建议

| 条件 | 建议 |
|---|---|
| 有研报 + 任一锚点 WARN/FAIL | `/auto-factor:align --mode full` |
| 全 PASS 或无研报 | `/auto-factor:experience`（研究主线终点；成熟需发布时由用户显式调用 `/auto-aliyun:aliyun-submit`） |
