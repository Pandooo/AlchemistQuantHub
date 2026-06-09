---
matrix_schema:
  form: INDEX
  raw_structure: parent_dataset_index
  matrix_conversion: not_direct_dataset
  conversion_note: 港股利润表子目录索引, 缺少已确认 parquet 字段契约前不直接转 matrix。
---
# is — 港股利润表 (Wind HKGSDIncome)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]]

数据来源: Wind `HKGSDIncome` (落地库, 半自动搬运)
用途: 港股利润表 MRQ 原始报表, 68 列 Wind 字段命名, 含 EBITDA/毛利率等衍生字段。

**完整说明、字段表、主键规则、使用约束见父 README**: [[raw/wind/hk_eq_stock_fininfo/README|`../README.md`]]

口径目录:

- [`MRQ/`](MRQ/) — 累计流量 (begin_dt → end_dt), 按 `end_dt` 年度分区 (1990~今)

主键: `(s_info_compcode, begin_dt, end_dt, report_type, statement_type, object_id)`
业务键去重: 按 `ann_dt DESC` `keep=last`。
## Matrix 转换状态

- raw 结构标签: `parent_dataset_index`
- 转换状态: `not_direct_dataset`
- 说明: 港股利润表子目录索引, 缺少已确认 parquet 字段契约前不直接转 matrix。

