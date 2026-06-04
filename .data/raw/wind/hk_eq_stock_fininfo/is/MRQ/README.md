---
matrix_schema:
  ann_date_col: ann_dt
  biz_date_col: end_dt
  symbol_col: s_info_compcode
  form: OTV
  field_roles:
    ann_date: ann_dt
    biz_date: end_dt
    symbol: s_info_compcode
---

# is/MRQ — 港股利润表 (累计流量)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]] · [[raw/wind/hk_eq_stock_fininfo/is/README|↑ is]]

数据来源: Wind `HKGSDIncome`
口径: MRQ 累计流量 (`begin_dt` → `end_dt` 区间)

**完整字段表/主键/多版本处理/JOIN 规则见上级 README**: [[raw/wind/hk_eq_stock_fininfo/README|`../../README.md`]]

目录结构:

```
{year}.parquet    # 按 end_dt 年份分区 (1990~今)
```

主键: `(s_info_compcode, begin_dt, end_dt, report_type, statement_type, object_id)`
业务键去重: 按 `ann_dt DESC` `keep=last`。

> 含 68 列: 收入/成本/营业利润/税前利润/净利润 + 金融保险行业专属 + EBITDA/毛利率等衍生字段。
> `fiscal_year` 字段标注会计年度, 与日历年度可能错位 (港股 3/6/12 月末财报日常见)。
