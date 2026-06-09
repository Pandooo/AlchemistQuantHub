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

# CF / MRQ — 现金流量表原始累计值 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

聚源 `LC_CashFlowStatementAll` (table_id=271, 182 列, 1989-12-31 至今, 但 A 股完整披露自 1997) + `LC_STIBCashFlowState` (科创板)
→ `cn_eq_stock_fininfo_wind` 派生管线 (`mapping.yaml` v1.3-verified, CF 一致率 99.87%)
→ Wind snake_case 业务字段 + gild 元数据 + `wind_code` / `report_period`。

完整字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**MRQ** = 年初至今累计值 (flow_ytd 类) + 少量 balance 字段 (期初/期末现金), `transform = RENAME_FROM_GILD_MRQ` — 仅字段重命名 + 元数据透传。

## 3. 字段

**101 列** = 87 业务 (85 rename + 2 derived: `net_incr_loans_other_bank` / `s_dismantle_capital_add_net`, 均为 coalesce 多源拆借) + 14 元数据/便利列。

`cf.not_available` 5 项 (含 `FREE_CASH_FLOW`) + `wind_specific` 21 项不导出。完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.cf`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70} (CF 表无 30 / NaN 样本)。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/cf/MRQ/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))

ocf_ytd = df_at_d['net_cash_flows_oper_act']  # 经营活动现金流净额 (累计)
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/cf/MRQ/{year}.parquet`
- 年份: 1997-2026 (30 个, A 股 CF 自 1997 完整披露), 2024 shape ≈ (21293, 101)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/cf/MRQ/`
- `FREE_CASH_FLOW` (FCFF) wind 专有算法不可还原 (验证一致率 1.29%), 不进字段表
- 不提供 H 口径
- CF 起始年比 BS/IS 晚 6 年 (gild 上游限制)
