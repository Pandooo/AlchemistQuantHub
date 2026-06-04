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

# IS / TTM — 利润表滚动 12 月 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `is/MRQ` 派生 (`transform = TTM_from_MRQ`, depends_on=`fininfo_wind_is_mrq`)。
上游聚源 `LC_IncomeStatementAll` + `LC_STIBIncomeState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**TTM** = 滚动 12 月: 基于 Q 差分序列累加 4 个季度
`TTM[t] = Q[t] + Q[t-1] + Q[t-2] + Q[t-3]`

等价写法 (MRQ 形式): `TTM[t] = MRQ[t] + MRQ[t.Q4, y-1] - MRQ[t.year_match, y-1]`

- 需要至少 Q1~Q4 四个季度点位齐备, 早期年份点可能缺 TTM
- 仅对 flow_ytd 字段计算

## 3. 字段

**76 列** = 62 业务 (flow_ytd 子集) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.is`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 5 类 bulletintype。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/TTM/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))

net_profit_ttm = df_at_d['net_profit_excl_min_int_inc']  # 归母净利润 TTM
revenue_ttm = df_at_d['oper_rev']                         # 营业收入 TTM
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/is/TTM/{year}.parquet`
- 年份: 1992-2026 (35 个, 较 MRQ 晚 1 年 — 需 Q1-Q4 齐备), 2024 shape ≈ (23592, 76)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/is/TTM/`
- 起始年比 MRQ 晚 1 年 (TTM 基数对齐需求)
- 上游 MRQ 修正会跨年联动重算 TTM
