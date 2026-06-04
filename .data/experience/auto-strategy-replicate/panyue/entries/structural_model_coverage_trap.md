---
tags: [failure, factor_spec, coverage, data_consume]
phase: align
severity: high
strategy: garp_low_vol_dividend_growth
source: align_r8_r9
date: 2026-05-23
---

# 结构模型覆盖率陷阱 — 理论优 ≠ 实践优

> 导航: [[../SUMMARY|← 经验摘要]] · [[rqalpha_dividend_split_nav_bias|← 分红送转偏差]] · [[cumulative_np_single_quarter_diff|← 累计差分]]

## 现象

GARP 低波红利成长组合 r8 尝试用结构模型计算预期股息率:
- 原方法 (r7): `E_DPS / close` (gogoal 一致预期每股股利直接法)
- 新方法 (r8): `(E_NP × 历史3年平均支付率) / close` (📖 p8-10 利润分配框架)

理论上结构模型更精细 (考虑利润分配能力), 预期 +3-5pp. 实测结果: **年化 -1.5pp (10.24% vs 11.34%)**.

## 根因

数据覆盖率断崖:

| 方法 | 覆盖股票数 (T=2019-06-30) | 占 step5 输出 |
|------|--------------------------|---------------|
| E_DPS 直接法 | ~220 | ~95% |
| 结构模型 | ~130 | ~60% |

结构模型需同时满足: E_NP 有值 + 历史3年有分红 + 未分配利润 > 0, 三个条件交集仅 ~60%. 覆盖率损失导致:
1. step6 可选股减少 → step7 top50 质量下降
2. 部分优质高分红股因缺 E_NP 或历史分红被排除

## 教训

**数据覆盖率是选择算法的第一约束**:
1. 任何算法改进前, 先在 3-5 个代表性截面计算新旧方法的覆盖率对比
2. 覆盖率损失 > 15% 时, 需强有力的理论 + 实证支持才可替换
3. 多条件交集的覆盖率 ≈ 各条件覆盖率的乘积 (独立时), 3 个 80% 条件交集 ≈ 51%

## 诊断方法

```python
# 覆盖率对比脚本框架
for T in [pd.Timestamp("2012-06-30"), pd.Timestamp("2015-06-30"), 
          pd.Timestamp("2019-06-30"), pd.Timestamp("2022-06-30")]:
    pool = step5_output(T)
    old_count = count_valid(old_method, pool, T)
    new_count = count_valid(new_method, pool, T)
    print(f"{T}: old={old_count}/{len(pool)} new={new_count}/{len(pool)} Δ={new_count-old_count}")
```

## 适用范围

- 任何将简单因子替换为复合因子的场景 (e.g. PE → EP×质量评分)
- 多数据源交叉的因子 (e.g. 一致预期 + 财务 + 行情)
- 选股漏斗中间步骤的筛选指标替换
