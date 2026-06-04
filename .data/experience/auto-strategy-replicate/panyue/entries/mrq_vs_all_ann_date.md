---
tags: [failure, data_consume, pit, financial_matrix, ricequant]
phase: construct
severity: critical
strategy: garp_low_vol_dividend_growth
source: align_r3
date: 2026-05-22
---

# MRQ 表 vs ALL 表 — ann_date 选择决定 PIT 安全性

> 导航: [[../SUMMARY|← 经验摘要]] · [[cumulative_np_single_quarter_diff|累计差分]] · [[diagnosis_priority_chain|诊断优先级链]]

## 现象

策略 r1 回测年化 -0.09%（SPEC 预期 18.14%），7 步漏斗选股几乎零 alpha。

## 根因

ricequant `cn_cs_fin` 数据有两类表：
- **MRQ (Most Recent Quarter)**: 每个 (secu_code, quarter) 只保留**最新修订版**，`info_date` 是最终修订日（非首次公告日）
- **ALL**: 保留**所有历史发布版本**，`info_date` 是每次发布的实际日期

用 MRQ 表的 `info_date` 作为 matrix `ann_date` 时，财务数据的可见时间系统性滞后 1-2 年。例如茅台 2019-Q1：
- MRQ ann_date = 2020-04-28（最终修订日）
- ALL min(info_date) = 2019-04-25（首次公告日）

`MatrixAdapter.state_at(T)` 按 `ann_date <= T` 过滤，MRQ 导致 `state_at(2020-06-30)` 只能看到 2019-Q1 的数据（1 年前的），而 ALL 表下 2019-Q1 在 2019-04-25 即可见。

## 修复

从 ALL 表重建财务 matrix，取 `min(info_date)` per (secu_code, quarter) 作为 `ann_date`：

```python
idx = raw.groupby(["secu_code", "quarter"])["info_date"].idxmin()
first_pub = raw.loc[idx]
```

## 影响

修复后年化从 -0.09% 恢复到 6.46%（r3）。

## 适用范围

- 所有使用 ricequant `cn_cs_fin` 构建的 PIT matrix
- 涉及 4 个 matrix: `is_q_np_parent`, `is_pit_net_profit_ttm`, `bs_pit_sewithoutmi`, `bs_pit_undistributed_profit`
- 任何需要 PIT 安全的财务数据消费场景
