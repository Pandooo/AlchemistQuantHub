---
type: 失败经验
phase: spec
strategy: low_vol_dividend_growth
tags: [字段映射, 语义验证, matrix元数据, SPEC]
created: 2026-05-21
---

# matrix 字段映射前必须读 .md 交叉验证

> 导航: [[../SUMMARY|← 经验摘要]] · [[low_vol_dividend_growth_pit_consumption|PIT 消费]] · [[low_vol_dividend_growth_factor_semantics|因子口径消融]]

## 经验

SPEC §5 将 `total_turnover` 映射到 `gild_cn_eq_stock_quote_1d_turnover_deals`, 注释标为"成交金额". 实际 `turnover_deals` = 成交笔数 (trade count), 不是成交金额 (turnover value). 字段名相似但语义完全不同.

## 正确做法

写入 SPEC §5 数据合约前, 对每个 matrix 字段:
1. `Read .data/matrix/<name>.md` 读元数据
2. 核对字段含义 / 单位 / 口径
3. 不匹配 → AskUserQuestion

## 泛化适用

任何研报复现中, matrix 字段映射是高频出错点. 字段名的直觉判断不可靠 — "deals" 听起来像"交易"但实际是"笔数", "turnover" 在不同上下文含义不同 (换手率 / 成交额 / 成交量).
