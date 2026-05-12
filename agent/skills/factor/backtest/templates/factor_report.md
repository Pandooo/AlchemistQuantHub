# {FACTOR_CODE} — Phase A 因子报告

> round: r{N} | factor_name: {FACTOR_NAME} | category: {CATEGORY} | version: {VERSION}
> universe: {UNIVERSE} | frequency: {FREQUENCY} | 区间: {START} ~ {END}
> 生成时间: {GENERATED_AT} | 来源: `factor/research/{USER}/{NAME}/exploration/factor.py::{FACTOR_CODE}`

---

## §1 核心指标 (SPEC §4 锚点对照)

| 指标 | 本次值 | SPEC 锚点 | 偏差 | 状态 |
|---|---|---|---|---|
| Rank IC mean (20d) | {ic_20d_mean} | {spec_ic_20d} | {diff_ic} | {status_ic} |
| ICIR 年化 (20d) | {icir_20d} | {spec_icir_20d} | {diff_icir} | {status_icir} |
| IC t-stat | {ic_t} | — | — | {status_t} |
| n_periods | {ic_n} | — | — | — |
| 多空年化 (G_top - G_1) | {ls_ann} | {spec_ls_ann} | {diff_ls} | {status_ls} |
| 多空 Sharpe | {ls_sharpe} | {spec_ls_sharpe} | {diff_sharpe} | {status_sharpe} |
| 多空 MaxDD | {ls_maxdd} | {spec_ls_maxdd} | {diff_dd} | {status_dd} |
| 多头年化超额 | {long_excess} | {spec_long_excess} | {diff_excess} | {status_excess} |
| coverage / missing | {coverage} / {missing} | ≥ 0.90 | — | {status_cov} |

> 状态: PASS / WARN / FAIL (按 SPEC §4 容忍度判定; align(full) 会重新审计)

---

## §2 各 horizon IC 详细

| horizon | ic_mean | ic_std | ic_t | ic_ir | ICIR 年化 | ic_n |
|---|---|---|---|---|---|---|
| 1d | {ic1_mean} | {ic1_std} | {ic1_t} | {ic1_ir} | {icir1} | {ic1_n} |
| 5d | {ic5_mean} | {ic5_std} | {ic5_t} | {ic5_ir} | {icir5} | {ic5_n} |
| 20d | {ic20_mean} | {ic20_std} | {ic20_t} | {ic20_ir} | {icir20} | {ic20_n} |

数据源: `ic.parquet`

---

## §3 分组单调性 (10 分组)

| 组 | 年化收益 | Sharpe | MaxDD | Calmar |
|---|---|---|---|---|
| G_0 (低) | {g0_ann} | {g0_sharpe} | {g0_dd} | {g0_calmar} |
| ... | | | | |
| G_9 (高) | {g9_ann} | {g9_sharpe} | {g9_dd} | {g9_calmar} |

- pairwise 单调性: {monotonicity_10}
- top_group_id (期望按 SPEC §3.X 方向声明): {top_group_id}
- 多空 (G_9 - G_0) 终态: {ls_spread_final}

数据源: `groups_10.parquet`

---

## §4 业务嗅探 (sanity check)

> 渲染入口: `scripts/sanity_check.py:render_markdown_section(report)`

{SANITY_CHECK_RENDERED_SECTION}

- has_suspect: {has_suspect}
- suspect_breaches: {suspect_breaches}

---

## §5 原文锚点对账 (条件 — research_replication)

> 来源类型 `research_replication` 时填; `matrix_derived` 类型省略本节.

| 锚点 ID | 名称 | 论文值 | 本次值 | 偏差 | 容忍区间 (SPEC §4.3) | 状态 |
|---|---|---|---|---|---|---|
| ... | ... | ... | ... | ... | ... | ... |

---

## §6 charts 索引

- ![cumulative_ic](charts/cumulative_ic.png) — 累计 IC
- ![groups_nav](charts/groups_nav.png) — 10 分组净值
- ![long_short_nav](charts/long_short_nav.png) — G_N-G_1 多空 + 回撤
- ![annual_heatmap](charts/annual_heatmap.png) — G_top 月度热力
- ![factor_distribution](charts/factor_distribution.png) — 因子值分布
- ![coverage_series](charts/coverage_series.png) — 覆盖率时序

---

## §7 下一步路由建议

| 条件 | 建议 |
|---|---|
| has_suspect = true | 修代码 / 排查 quant_core / 显式覆盖 — 阻 standard |
| 有研报 + 任一锚点 WARN/FAIL | `/auto-factor:align --mode full` |
| 全 PASS 且非 SUSPECT | `/auto-factor:standard` |
