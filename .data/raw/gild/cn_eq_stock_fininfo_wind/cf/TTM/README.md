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

# CF / TTM — 现金流量表滚动 12 月 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `cf/MRQ` 派生 (`transform = TTM_from_MRQ`, depends_on=`fininfo_wind_cf_mrq`)。
上游聚源 `LC_CashFlowStatementAll` + `LC_STIBCashFlowState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**TTM** = 滚动 12 月: 基于 Q 差分序列累加 4 个季度
`TTM[t] = Q[t] + Q[t-1] + Q[t-2] + Q[t-3]`

- 需要 Q1~Q4 四个季度齐备
- 仅对 flow_ytd 字段计算, balance 字段不进 TTM

## 3. 字段

**69 列** = 55 业务 (flow_ytd 子集) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.cf`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70}。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/cf/TTM/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))

ocf_ttm = df_at_d['net_cash_flows_oper_act']  # 经营现金流 TTM
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/cf/TTM/{year}.parquet`
- 年份: 1998-2026 (29 个, 较 MRQ 晚 1 年 — 需 Q1-Q4 齐备), 2024 shape ≈ (21083, 69)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/cf/TTM/`
- 列数少于 MRQ (101 → 69)
- 起始年比 MRQ 晚 1 年
- `FREE_CASH_FLOW` 不可还原 (策略侧自算: `net_cash_flows_oper_act - capex` 不与 wind 一致)
