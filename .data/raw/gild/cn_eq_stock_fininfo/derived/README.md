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

# derived — 财务衍生指标

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 LC_FSDerivedData (pit) + FIN_TTMDerivative (ttm), 官方计算的衍生指标。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | LC_FSDerivedData / FIN_TTMDerivative |
| 导出脚本 | gild_export.py (key=derived_pit/derived_ttm) |

## 2. 子目录结构

| 子目录 | 源表 | 口径 | 列数 | 单年行数 |
|---|---|---|---|---|
| `pit/` | LC_FSDerivedData | PIT 原始 | 59 | 18,847 |
| `ttm/` | FIN_TTMDerivative | 官方 TTM | 193 | 31,854 |

## 3. 公共约束

- 市场: A 股全市场 (含科创板)
- 分区: 按 enddate 年份 `{YYYY}.parquet`
- PIT 防前视: `infopubldate <= signal_date`
