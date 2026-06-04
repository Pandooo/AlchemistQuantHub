---
tags: [theory, exec_constraint, rqalpha, framework]
phase: construct
severity: medium
strategy: garp_low_vol_dividend_growth
source: align_r9
date: 2026-05-23
---

# rqalpha commission_multiplier 计算规则

> 导航: [[../SUMMARY|← 经验摘要]] · [[rqalpha_dividend_split_nav_bias|← 分红送转偏差]]

## 规则

rqalpha 佣金计算:
- **base_rate**: 0.0008/side (即万八, 买卖各收一次)
- **commission_multiplier**: 乘数, 作用于 base_rate
- **印花税**: 卖出千一 (0.001), **不受 multiplier 影响**

## 计算公式

```
单边佣金 = close × shares × base_rate × multiplier
买入总费 = 单边佣金
卖出总费 = 单边佣金 + 印花税 (close × shares × 0.001)
双边总费 = 买入佣金 + 卖出佣金 + 印花税
```

## 常见目标换算

| 目标费率 (双边) | multiplier | 计算过程 |
|----------------|-----------|---------|
| 千二 (0.2%) | 0.625 | 0.0008×0.625×2 + 0.001 = 0.002 |
| 千三 (0.3%) | 1.25 | 0.0008×1.25×2 + 0.001 = 0.003 |
| 千四 (0.4%) | 1.875 | 0.0008×1.875×2 + 0.001 = 0.004 |
| 千五 (0.5%) | 2.5 | 0.0008×2.5×2 + 0.001 = 0.005 |

## 易错点

1. **multiplier 不是直接乘总费率**: multiplier=1.25 不是"总费率×1.25", 而是"base_rate×1.25"
2. **印花税不受 multiplier 影响**: 印花税固定千一, 无论 multiplier 取多少
3. **"双边千三"的拆分**: 买 10bps + 卖 10bps + 印花 10bps = 30bps, multiplier=1.25

## 适用范围

- 所有 rqalpha 回测策略的佣金配置
- 研报声明"双边 X‰"时, 用 `multiplier = (X/1000 - 0.001) / (2 × 0.0008)` 换算
