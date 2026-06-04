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

# hk_eq_stock_fininfo/is — 港股利润分配表 (竖表)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]]

港股利润表细项明细竖表, 来源 `HK_IncomeStatement`。与 bs/cf 不同, IS 表无 `itemname`/`financialitem` 字段。公共语义见上级 `../README.md`。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_IncomeStatement` + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_is) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 |
| 时间 | 1996 至今, 按 EndDate 年度分区 |
| 频率 | 财报期 |

## 3. 数据组织形式

**OTIV** (竖表) — 科目维度仅由 `projectname` + `itemtype` 承载 (无 itemname/financialitem)。值列: `lastperiodaccount` (上期) + `thisperiodaccount` (本期)。

## 4. 目录结构

```
is/
├── 1996.parquet ~ 2026.parquet
├── incr.parquet
└── README.md
```

## 5. 主键与唯一性

业务主键: `(companycode, enddate, projectname, ifmerged, ifadjusted, periodmark)` — 比 bs/cf 少 itemname。

## 6. 注意事项

1. 无 `itemname`/`financialitem` (聚源 DDL 与 bs/cf 不一致), 跨表 JOIN 注意字段对齐
2. `thisperiodaccount`/`lastperiodaccount` 精度 number(22,6), 比 bs 的 number(19,4) 高
3. JOIN 膨胀 ~16x, 货币与准则混杂 (同 bs)

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 6,238,823 |
| 列数 | 22 |
