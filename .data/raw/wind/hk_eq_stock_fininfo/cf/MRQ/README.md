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

# cf/MRQ — 港股现金流量表 (累计流量)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]] · [[raw/wind/hk_eq_stock_fininfo/cf/README|↑ cf]]

数据来源: Wind `HKGSDCashFlow`
口径: MRQ 累计流量 (`begin_dt` → `end_dt` 区间)

**完整字段表/主键/多版本处理/JOIN 规则见上级 README**: [[raw/wind/hk_eq_stock_fininfo/README|`../../README.md`]]

目录结构:

```
{year}.parquet    # 按 end_dt 年份分区 (1998~今)
```

主键: `(s_info_compcode, begin_dt, end_dt, report_type, statement_type, object_id)`

> 含 33 列: 经营/投资/筹资三大活动净现金流 + 各细项。
> cf 深度最浅 (~32 个年份文件), 港股现金流量表强制披露始于 1998 年左右。
