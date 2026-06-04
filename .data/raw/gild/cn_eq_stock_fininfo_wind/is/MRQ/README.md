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

# IS / MRQ — 利润表原始累计值 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

聚源 `LC_IncomeStatementAll` (table_id=269, 175 列, 1989-12-31 至今) + `LC_STIBIncomeState` (科创板)
→ `cn_eq_stock_fininfo_wind` 派生管线 (`mapping.yaml` v1.3-verified, IS 一致率 99.70%)
→ Wind snake_case 业务字段 + gild 元数据 + `wind_code` / `report_period`。

完整字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**MRQ** = 年初至今累计值 (flow_ytd 类), `transform = RENAME_FROM_GILD_MRQ` — 仅字段重命名 + 元数据透传, 不做衍生计算。

## 3. 字段

**79 列** = 65 业务 (62 rename + 3 derived: `less_handling_chrg_comm_exp` / `less_impair_loss_assets` / `fin_exp_int_inc`) + 14 元数据/便利列。

`is.not_available` 7 项 (含 `EBIT` / `EBITDA` / `NET_PROFIT_AFTER_DED_NR_LP`) + `wind_specific` 13 项不导出。完整映射见 [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.is`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70, 30, NaN} 全部 5 类。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/MRQ/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/is/MRQ/{year}.parquet`
- 年份: 1991-2026 (36 个), 2024 shape ≈ (23598, 79)

## 7. 限制

- 仅合并报表 (`ifmerged=1`); 母公司读 `cn_eq_stock_fininfo/is/MRQ/`
- 不提供 H 口径 (半年读上游)
- 科创板 `bulletintype` / `accountingstandards` 为 NaN, 按 et=20 处理
