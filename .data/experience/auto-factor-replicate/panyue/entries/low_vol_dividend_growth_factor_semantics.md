---
type: 理论经验
phase: spec → construct
strategy: low_vol_dividend_growth
tags: [因子口径, 比率vs差分, 消融实验, ROE]
created: 2026-05-21
---

# 复现类因子口径有歧义时做消融实验

> 导航: [[../SUMMARY|← 经验摘要]] · [[low_vol_dividend_growth_pit_consumption|PIT 消费]] · [[low_vol_dividend_growth_field_mapping|字段映射]]

## 经验

ROE 成长因子原文写"ROE 同比增长", 可实现为差分 `roe_t - roe_{t-4}` 或比率 `(roe_t - roe_{t-4}) / abs(roe_{t-4})`. AQH 用比率, AAQ 用差分. 比率在分母接近 0 时爆炸 (范围 [-125, 98] vs 差分 [-1, 1]), 导致因子分布极端 → 后续组合行为完全不同.

## 泛化规则

1. 原文未明确口径时, 不默认用"更严格"的数学形式 — 应在 SPEC 语义决策表中列出选项
2. 比率类公式 (除法) 优先检查分母接近 0 的情况 → 若有, 优先差分
3. 条件允许时在 exploration 阶段做消融实验: 同一因子两种口径分别跑 IC, 看哪个更接近原文
4. 因子 IC 合理 ≠ 组合复现正确 — 无原文单因子锚点只能 provisional_pass

## 相关

- 红利率: DPS 直接除 vs 双分支 (有预测用预测, 无预测用历史) → 覆盖率差异 20%+
- 条件选股策略: 先看构建健康 (pool 覆盖率 / 调仓期完整性) 再看收益
