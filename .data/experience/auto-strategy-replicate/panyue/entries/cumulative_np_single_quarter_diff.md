---
tags: [failure, factor_spec, financial_data, ricequant]
phase: align
severity: medium
strategy: garp_low_vol_dividend_growth
source: align_r4
date: 2026-05-22
---

# 累计净利润 vs 单季净利润 — 差分后才能计算单季 ROE

> 导航: [[../SUMMARY|← 经验摘要]] · [[mrq_vs_all_ann_date|MRQ vs ALL]] · [[growth_rate_ambiguity_diff_vs_ratio|增速口径歧义]]

## 现象

修复 ann_date 后（r3），年化 6.46%，Step7 ROE 增速信号对景气拐点不敏感，2015/2017 等成长强势年系统性偏低。

## 根因

ricequant 利润表 `net_profit_parent_company` (含 ALL 表) 存储的是**年度累计值**，非单季值：
- Q1 (3月31日): 当年 Q1 净利润 = 累计值（累计=单季）
- Q2 (6月30日): 当年 Q1+Q2 净利润（累计 H1）
- Q3 (9月30日): 当年 Q1+Q2+Q3 净利润（累计前三季）
- Q4 (12月31日): 全年累计净利润

验证（茅台 600519 2021 年）:
- Q1: 139.5 亿（单季）
- Q2: 246.5 亿（H1 累计，非 Q2 单季 ~107 亿）
- Q3: 372.7 亿（前三季累计）
- Q4: 524.6 亿（全年累计）

直接使用累计值计算 ROE 并做 YoY 对比，得到的是"累计 ROE 增速"而非"单季 ROE 增速"。累计口径更平滑，对近季盈利拐点不敏感。

## 修复

差分提取单季净利润：

```python
def _cum_to_single_q(self, cum_ser, year, quarter):
    val = self._qval(cum_ser, year, quarter)
    if pd.isna(val):
        return np.nan
    if quarter == 1:
        return val  # Q1 累计 = 单季
    prev = self._qval(cum_ser, year, quarter - 1)
    if pd.isna(prev):
        return np.nan
    return val - prev  # 本期累计 - 上期累计 = 单季
```

## 影响

修复后年化从 6.46% 提升到 7.99%（+1.53pp），2015 年 +9pp，2017 年 +9pp。

## 适用范围

- 所有使用 ricequant 利润表指标的因子/策略
- 需要"单季"口径的场景：单季 ROE/ROA、单季营收增速、单季毛利率等
- 资产负债表项（SE、未分配利润）是时点值，不需差分
