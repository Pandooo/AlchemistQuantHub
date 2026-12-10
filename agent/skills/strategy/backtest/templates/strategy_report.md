# {{STRATEGY_CODE}} — 策略回测报告

> round: r{{N}} | strategy_name: {{STRATEGY_NAME}} | category: {{CATEGORY}} | version: {{VERSION}}
> universe: {{UNIVERSE}} | frequency: {{FREQUENCY}} | 区间: {{START}} ~ {{END}}
> 生成时间: {{GENERATED_AT}} | 来源: `strategy/{{USER}}/{{CAT}}/{{NAME}}/exploration/strategy.py::{{STRATEGY_CODE}}`

---

## §1 核心指标 (SPEC §4 锚点对照)

| 指标 | 本次值 | SPEC 锚点 | 偏差 | 状态 |
|---|---|---|---|---|
| 年化收益 | {{ann_return}} | {{spec_ann_return}} | {{diff_ann}} | {{status_ann}} |
| Sharpe | {{sharpe}} | {{spec_sharpe}} | {{diff_sharpe}} | {{status_sharpe}} |
| 最大回撤 | {{max_dd}} | {{spec_max_dd}} | {{diff_dd}} | {{status_dd}} |
| Calmar | {{calmar}} | {{spec_calmar}} | {{diff_calmar}} | {{status_calmar}} |
| 月胜率 | {{win_rate}} | {{spec_win_rate}} | {{diff_wr}} | {{status_wr}} |
| 年化超额 (vs benchmark) | {{excess_ann}} | {{spec_excess}} | {{diff_excess}} | {{status_excess}} |
| 换手率 (年化) | {{turnover}} | — | — | — |

> 状态: PASS / WARN / FAIL (按 SPEC §4 容忍度判定; align(full) 会重新审计)

---

## §2 分年度绩效

| 年份 | 年化收益 | Sharpe | 最大回撤 | 超额收益 |
|---|---|---|---|---|
| {{YEAR_ROW}} |

---

## §3 持仓分析

| 指标 | 值 |
|---|---|
| 平均持仓数 | {{avg_positions}} |
| 最大单只权重 | {{max_weight}} |
| 平均调仓频次 (次/年) | {{rebal_freq}} |
| 行业集中度 (HHI) | {{hhi}} |

---

## §4 原文锚点对账 (条件 — research_replication)

> 来源类型 `research_replication` 时填; `self_research` 类型省略本节.

| 锚点 ID | 名称 | 论文值 | 本次值 | 偏差 | 容忍区间 | 状态 |
|---|---|---|---|---|---|---|
| ... | ... | ... | ... | ... | ... | ... |

---

## §5 charts 索引

- ![nav_curve](charts/nav_curve.png) — 策略净值 vs 基准
- ![drawdown](charts/drawdown.png) — 回撤时序
- ![monthly_returns](charts/monthly_returns.png) — 月度收益热力图
- ![position_heatmap](charts/position_heatmap.png) — 持仓变化热力图

---

## §6 下一步路由建议

| 条件 | 建议 |
|---|---|
| 有研报 + 任一锚点 WARN/FAIL | `/auto-strategy:align --mode full` |
| 全 PASS | `/auto-strategy:experience`（研究主线终点；成熟需发布时由用户显式调用 `/auto-aliyun:aliyun-submit`） |
