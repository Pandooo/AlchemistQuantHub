---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secucode
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secucode
---

# hk_eq_stock_fininfo/bs — 港股资产负债表 (竖表)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]]

港股资产负债表细项明细竖表, 来源 `HK_BalanceSheet`。SQL 硬过滤 `IfMerged=1 AND IfAdjusted=2` (合并+未调整)。公共语义见上级 `../README.md`。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_BalanceSheet` + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_bs) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 |
| 时间 | 1997 至今, 按 EndDate 年度分区 |
| 频率 | 财报期 |

## 3. 数据组织形式

**OTIV** (竖表) — Object (companycode) × Time (enddate) × Item (projectname/itemname) × Value (amountatbegin/amountatend)。

## 4. 目录结构

```
bs/
├── 1997.parquet ~ 2026.parquet
├── incr.parquet
└── README.md
```

## 5. 主键与唯一性

业务主键: `(companycode, enddate, projectname, itemname, ifmerged, ifadjusted, periodmark)` — 按 secucode 会膨胀 ~16x。

## 6. 注意事项

1. 科目名 ~9800 unique, 同一业务含义可能多种写法, pivot 前建议先做映射表
2. 货币 200+ 枚举, 跨公司聚合前按 `currencyunit` 过滤或折算
3. 会计准则混杂, 科目代码 (`financialitem`/`itemtype`) 枚举依赖准则切换

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 4,440,880 |
| 列数 | 24 |
| 2024 年公司数 | 3,295 |
