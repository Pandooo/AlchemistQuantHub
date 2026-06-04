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

# cf — 现金流量表 (Cash Flow Statement)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/cn_eq_stock_fininfo/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo/README|↑ cn_eq_stock_fininfo]]
> 下游 matrix: [[matrix/gild_cn_eq_stock_fininfo_is_mrq_infopubldate_days_annual|is_mrq_infopubldate_days_annual]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_infopubldate_days|is_q_infopubldate_days]] · [[matrix/gild_cn_eq_stock_fininfo_is_q_npparentcompanyowners|is_q_npparentcompanyowners]]

聚源 PIT_CashFlowState 系列 (pit/q/ttm) 现金流量表。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据库 | 聚源 JYDB |
| 主表 | PIT_CashFlowState / PIT_QCashFlowState / PIT_CashFlowStateTTM |
| 导出脚本 | gild_export.py (key=cf/cf_q/cf_ttm) |

## 2. 子目录结构

| 子目录 | 源表 | 口径 | 列数 | 单年行数 |
|---|---|---|---|---|
| `pit/` | PIT_CashFlowState | PIT 原始累计 | 177 | 21,112 |
| `q/` | PIT_QCashFlowState | 官方单季 | 123 | 26,257 |
| `ttm/` | PIT_CashFlowStateTTM | 官方 TTM | 123 | 26,285 |

## 3. 公共约束

- 市场: A 股全市场 (含科创板)
- 口径过滤: `IfMerged=1, IfAdjusted=2`
- 分区: 按 enddate 年份 `{YYYY}.parquet`
- PIT 防前视: `infopubldate <= signal_date`
