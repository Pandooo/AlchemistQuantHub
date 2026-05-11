# SPEC §2.8 数据源切换对照表模板 (research_replication + 切换源时必填)

> 触发: SPEC 来源类型 = `research_replication` 且实际数据源 ≠ 原研报数据源 (e.g. 原报告 Wind, 实际 gogoal). 单数据源同源复现无需本段.

## 字段含义

- **原研报数据 / 原字段**: 论文/研报明文用的数据库 + 字段名
- **实际数据源 / 实际字段**: 本次复现实际可用的源 + matrix 切片
- **语义差异**: 数据源间在滚动周期 / 切换逻辑 / 字段口径上的具体差异
- **影响评估**: 预估对终态指标 (IC/IR/年化/Sharpe) 的漂移方向 + 量级

## 复制到 SPEC.md §5 数据合约段内

```markdown
### §5.X 数据源切换对照表

| 原研报数据 | 原字段 | 实际数据源 | 实际字段 | 语义差异 | 影响评估 |
|---|---|---|---|---|---|
| Wind `AShareConsensusData` | `eps_avg` (FY1) | gogoal `consensus` | `con_eps` where `con_year=con_date.year+1` | Wind FY1 滚动按年报公告日 / gogoal 5/1 切换 base_year | 样本错位 1-5 月 |
| Wind `AShareConsensusData` | `eps_dev` (FY1, 90d) | gogoal `sentiment_con_dev` | `eps_std_75d` where `con_year=base+1` | 90d vs 75d 滚动窗口 + 不同表 | β 量级 ±2~3% 漂移 |
| (主数据源不变, 沿用) | — | — | — | — | — |
```

## 为什么必填

切换数据源是 align 阶段差距归因的最大变量. 提前在 SPEC 显式列出差异, 让 backtest/align(full) 能直接 cross-reference, 不必从头猜测.

历史案例: analyst_forecast_bias r1 切换 Wind→gogoal 时未填本表, align(full) 阶段才发现 75d ≠ 90d / 5/1 切换 ≠ 公告日切换 等差异, 多空年化与原文差 -62%.
