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

# is — 利润表 (Income Statement)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT_IncomeState 系列 (pit/q/ttm) 利润表, 损益累计类。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | PIT_IncomeState / PIT_QIncomeState / PIT_IncomeStateTTM |
| 导出脚本 | gild_export.py (key=is/is_q/is_ttm) |

## 2. 子目录结构

| 子目录 | 源表 | 口径 | 列数 | 单年行数 |
|---|---|---|---|---|
| `pit/` | PIT_IncomeState | PIT 原始累计 | 120 | 21,326 |
| `q/` | PIT_QIncomeState | 官方单季 | 114 | 26,589 |
| `ttm/` | PIT_IncomeStateTTM | 官方 TTM | 112 | 26,613 |

## 3. 公共约束

- 市场: A 股全市场 (含科创板)
- 口径过滤: `IfMerged=1, IfAdjusted=2`
- 分区: 按 enddate 年份 `{YYYY}.parquet`
- PIT 防前视: `infopubldate <= signal_date`
