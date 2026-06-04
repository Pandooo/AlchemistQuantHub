---
matrix_schema:
  ann_date_col: ann_dt
  biz_date_col: report_period
  symbol_col: s_info_compcode
  form: OTV
  field_roles:
    ann_date: ann_dt
    biz_date: report_period
    symbol: s_info_compcode
---

# bs/MRQ — 港股资产负债表 (原始时点余额)

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]] · [[raw/wind/hk_eq_stock_fininfo/README|↑ hk_eq_stock_fininfo]] · [[raw/wind/hk_eq_stock_fininfo/bs/README|↑ bs]]

数据来源: Wind `HKGSDBalanceSheet`
口径: MRQ (Most Recent Quarter, 单季末时点余额, 未衍生)

**完整字段表/主键/多版本处理/JOIN 规则见上级 README**: [[raw/wind/hk_eq_stock_fininfo/README|`../../README.md`]]

目录结构:

```
{year}.parquet    # 按 report_period 年份分区 (1990~今)
```

主键: `(s_info_compcode, report_period, report_type, statement_type, object_id)`
业务键去重推荐: 按 `ann_dt DESC` `keep=last`, 业务键 `(s_info_compcode, report_period, report_type, statement_type)`。

> 含 74 列: 流动资产/非流动资产/流动负债/非流动负债/所有者权益 + 金融保险行业专属项。
> `crncy_code` 标注报表币种 (HKD/CNY/USD), 跨公司比较需先折算。
