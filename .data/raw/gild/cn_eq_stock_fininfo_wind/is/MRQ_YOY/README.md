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

# IS / MRQ_YOY — 利润表 MRQ 同比 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `is/MRQ` 派生 (`transform = YOY`, depends_on=`fininfo_wind_is_mrq`)。
上游聚源 `LC_IncomeStatementAll` + `LC_STIBIncomeState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**MRQ_YOY** = `(MRQ[t] - MRQ[t-4]) / abs(MRQ[t-4])`

- 分母取绝对值, 规避负基数翻转
- 基数为 0 或 NaN 时返回 NaN
- IS 为 flow_ytd 累计, MRQ_YOY 反映同期累计同比

## 3. 字段

**79 列** = 65 业务 (与 MRQ 一致, 全部进 YOY) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.is`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 5 类 bulletintype。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/is/MRQ_YOY/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/is/MRQ_YOY/{year}.parquet`
- 年份: 1992-2026 (35 个, 较 MRQ 晚 1 年 — 需 t-4 基数), 2024 shape ≈ (20998, 79)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/is/MRQ_YOY/`
- 上游 MRQ 修正会联动重算 MRQ_YOY (派生管线已处理)
- 不提供 H 口径
