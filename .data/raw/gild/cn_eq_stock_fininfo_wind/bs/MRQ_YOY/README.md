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

# BS / MRQ_YOY — 资产负债表 MRQ 同比 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

聚源 `LC_BalanceSheetAll` + `LC_STIBBalanceSheet` (科创板)
→ `cn_eq_stock_fininfo_wind` 派生管线 (`mapping.yaml` v1.3-verified)
→ 在 `bs/MRQ` 之上做同比计算, Wind 字段命名 + gild 元数据。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**MRQ_YOY** = `(MRQ[t] - MRQ[t-4]) / abs(MRQ[t-4])` — 上游 dataset `fininfo_wind_bs_mrq`, `transform = YOY`。

- 分母取绝对值, 规避负基数翻转
- 基数为 0 或 NaN 时返回 NaN
- BS 为 balance 类时点余额, MRQ_YOY 是本视图 BS 唯一衍生口径 (不出 Q/TTM)

## 3. 字段

**154 列** = 140 业务 (略少于 MRQ 的 141, 个别字段在历史样本全空被剔除) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.bs`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70, 30, NaN} 全部 5 类。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/bs/MRQ_YOY/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/bs/MRQ_YOY/{year}.parquet`
- 年份: 1992-2026 (35 个, 较 MRQ 起始晚 1 年, 因需 t-4 基数), 2024 shape ≈ (23044, 154)

## 7. 限制

- 同 `bs/MRQ/`: 仅合并报表 / wind 独有衍生不可还原 / 科创板 PIT 字段 NaN
- 上游 MRQ 修正联动重算: 历史 MRQ 修正后, 同期 MRQ_YOY 需联动重算 (派生管线已处理)
