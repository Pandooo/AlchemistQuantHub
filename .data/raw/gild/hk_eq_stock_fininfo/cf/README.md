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

# hk_eq_stock_fininfo/cf — 港股现金流量表 (竖表)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]]

港股现金流量表细项明细竖表, 来源 `HK_CashFlowStatement`。公共语义见上级 `../README.md`。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_CashFlowStatement` + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_cf) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 |
| 时间 | 1996 至今, 按 EndDate 年度分区 |
| 频率 | 财报期 |

## 3. 数据组织形式

**OTIV** (竖表) — 含 `itemname` + `financialitem` + `projectname` + `itemtype` 四层科目维度。值列: `lastperiodaccount` + `thisperiodaccount`。

## 4. 目录结构

```
cf/
├── 1996.parquet ~ 2026.parquet
├── incr.parquet
└── README.md
```

## 5. 主键与唯一性

业务主键: `(companycode, enddate, projectname, itemname, ifmerged, ifadjusted, periodmark)`

## 6. 注意事项

1. 港股准则 (LB=1374) 与 A 股 (LB=1876) 的 CF 科目分类差异较大, 跨准则聚合需注意
2. 中小型港股可能缺项, 现金流定义差异较大
3. JOIN 膨胀 ~16x, 货币与准则混杂 (同 bs)

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 5,034,131 |
| 列数 | 24 |
