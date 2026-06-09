---
tags: [theory, methodology, debugging]
phase: align
severity: high
strategy: garp_low_vol_dividend_growth
source: align_r1_r2
date: 2026-05-23
---

# 偏差诊断优先级链 — 先排大后排小

> 导航: [[../SUMMARY|← 经验摘要]] · [[mrq_vs_all_ann_date|← MRQ 表问题]] · [[structural_model_coverage_trap|← 覆盖率陷阱]]

## 问题

r1 年化 -0.09% 时, 首先修复了 gogoal E_NP 单位问题 (万元→元), 结果无变化 (r2 仍 -0.09%). 真正原因是 MRQ 表 ann_date 系统性滞后 (r3 修复后 +6.55pp).

**教训**: 在小问题上花时间, 忽略了大问题, 浪费了一整轮迭代.

## 诊断优先级链 (强制按序)

```
Level 1: 数据源选择
  ├── PIT 安全性 (ann_date 来源是否正确)
  ├── 表选择 (MRQ vs ALL / 年报 vs 季报)
  └── 数据源覆盖率 (是否覆盖目标 universe)
     ↓ 确认无误
Level 2: 字段映射
  ├── 字段语义匹配 (名称相似但含义不同)
  ├── 数据口径 (累计 vs 单期 / TTM vs 单季)
  └── 值的时间属性 (report_date vs announce_date)
     ↓ 确认无误
Level 3: 单位 / 格式
  ├── 数值单位 (万元 vs 元 / 每股 vs 总额 / 每10股 vs 每股)
  ├── 复权方式 (前复权 vs 后复权 vs 未复权)
  └── 日期格式 / 时区
     ↓ 确认无误
Level 4: 算法逻辑
  ├── 排序方向 (ascending vs descending)
  ├── 公式口径 (差分 vs 比率)
  └── 窗口长度 / 边界条件
     ↓ 确认无误
Level 5: 参数微调
  ├── 阈值选择
  ├── 佣金 / 滑点
  └── 约束模式
```

## 应用规则

1. **禁止跳级**: 不确认 Level 1 就不做 Level 4 的诊断
2. **每级快速验证**: Level 1 可通过 3-5 只标的抽检 ann_date 完成 (< 5 分钟)
3. **量级断崖即停**: 偏差 > 50% (如年化 -0.09% vs 18.14%) 几乎一定是 Level 1-2 问题
4. **单变量迭代**: 每轮只改一个 Level 的一个变量, 量化 Δ

## 适用范围

- 所有 align 阶段的偏差诊断
- 策略和因子通用
- 量级断崖 (偏差 > 50%) → 直接锁定 Level 1-2
- 中等偏差 (10-50%) → Level 2-3
- 小偏差 (< 10%) → Level 4-5
