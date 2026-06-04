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

# IS / Q — 利润表单季差分 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `is/MRQ` 派生 (`transform = Q_from_MRQ`, depends_on=`fininfo_wind_is_mrq`)。
上游聚源 `LC_IncomeStatementAll` + `LC_STIBIncomeState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**Q** = 单季度差分: `Q1 = MRQ`; `Qn = MRQ[Qn] - MRQ[Q(n-1)]`

- 仅对 `flow_ytd` 类字段做差分 (`field_types.yaml` 标注)
- `balance` 类字段直接透传 MRQ (IS 内极少)
- 上游 MRQ 修正会联动重算同年所有 Q 点

## 3. 字段

**76 列** = 62 业务 (flow_ytd 子集, 略少于 MRQ 的 65 — 个别 derived 不进 Q) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.is`, 配合 [`field_types.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/field_types.yaml) `is.*` 看哪些字段参与差分。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 5 类 bulletintype。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/Q/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/is/Q/{year}.parquet`
- 年份: 1991-2026 (36 个), 2024 shape ≈ (23537, 76)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/is/Q/`
- 单季差分对历史修正敏感, 上游修正会触发同年 Q 全重算
- 不提供 H 口径
