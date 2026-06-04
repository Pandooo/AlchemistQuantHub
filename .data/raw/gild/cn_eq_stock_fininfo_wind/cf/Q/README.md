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

# CF / Q — 现金流量表单季差分 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `cf/MRQ` 派生 (`transform = Q_from_MRQ`, depends_on=`fininfo_wind_cf_mrq`)。
上游聚源 `LC_CashFlowStatementAll` + `LC_STIBCashFlowState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**Q** = 单季度差分: `Q1 = MRQ`; `Qn = MRQ[Qn] - MRQ[Q(n-1)]`

- 仅对 `flow_ytd` 字段做差分
- balance 类字段 (如 `beginperiodcash`) **不进 Q 文件** (剔除冗余, 故 Q 列数 < MRQ)

## 3. 字段

**69 列** = 55 业务 (flow_ytd 子集, 剔除 MRQ 内的 balance 字段) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.cf`, 配合 [`field_types.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/field_types.yaml) `cf.*` 看哪些字段参与差分。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70}。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/cf/Q/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/cf/Q/{year}.parquet`
- 年份: 1997-2026 (30 个), 2024 shape ≈ (21179, 69)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/cf/Q/`
- 列数显著少于 MRQ (101 → 69), 设计上剔除 balance 类
- 上游 MRQ 修正会触发同年 Q 全重算
