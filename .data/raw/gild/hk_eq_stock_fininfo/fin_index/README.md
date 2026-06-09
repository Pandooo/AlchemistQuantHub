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

# hk_eq_stock_fininfo/fin_index — 港股财务指标 (横表)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]]

港股公司-报告期的 53 列预聚合财务指标横表, 涵盖 EPS/资产负债/营收利润/现金流四大模块, 开箱即用无需 pivot。仅港币列报。公共语义见上级 `../README.md`。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | `HK_FinancialIndex` (table_id=692) + `HK_SecuMain` |
| 导出脚本 | gild_export.py (key=hk_fin_index) |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | 港交所上市公司 (仅港币 currency=1100) |
| 时间 | 1996 至今, 按 EndDate 年度分区 |
| 频率 | 财报期 |

## 3. 数据组织形式

**OTTV** (横表) — 每行 = (公司, 报告期), 51 个指标列横放。SQL 硬过滤 `IfAdjusted=2`, 无 `IfMerged` 字段。

## 4. 目录结构

```
fin_index/
├── 1996.parquet ~ 2026.parquet
├── incr.parquet
└── README.md
```

## 5. 主键与唯一性

业务主键: `(companycode, enddate, periodmark, ifadjusted)` — 无 ifmerged (本表不区分)。

## 6. 注意事项

1. 官方拼写错误保留: `affiliatedcomapnyprofit` (typo), `nonurrentliability` (无 c)
2. `growthrate` 2008 年后停止维护, 本地为 object 类型, 需 `pd.to_numeric(errors='coerce')`
3. `abstrpubldate`/`changepubldate` 落为 object (历史脏值), 使用前需 `pd.to_datetime(errors='coerce')`
4. 仅港币 (currency=1100), 与 bs/is/cf 竖表混合 200+ 币种不同
5. 多个发布日期列 (infopubldate/abstrpubldate/performancepubldate 等), PIT 需明确选哪个

## 7. 数据量速览

| 指标 | 值 |
|---|---|
| 2024 年行数 | 113,350 |
| 列数 | 53 |
