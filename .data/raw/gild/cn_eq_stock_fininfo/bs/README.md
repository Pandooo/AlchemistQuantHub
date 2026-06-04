---
matrix_schema:
  ann_date_col: infopubldate
  biz_date_col: enddate
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: infopubldate
    biz_date: enddate
    symbol: secu_code
---

# bs — 资产负债表 (Balance Sheet)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT_BalanceSheet (含科创板) 的 PIT 多版本资产负债表, 时点余额类。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | PIT_BalanceSheet |
| 导出脚本 | gild_export.py (key=bs) |

## 2. 子目录结构

| 子目录 | 源表 | 口径 | 列数 | 单年行数 |
|---|---|---|---|---|
| `pit/` | PIT_BalanceSheet | PIT 原始累计 | 223 | 21,373 |

## 3. 公共约束

- 市场: A 股全市场 (含科创板)
- 口径过滤: `IfMerged=1, IfAdjusted=2`
- 分区: 按 enddate 年份 `{YYYY}.parquet`
- PIT 防前视: `infopubldate <= signal_date`
- BS 是余额类, 不存在 Q/TTM 衍生
