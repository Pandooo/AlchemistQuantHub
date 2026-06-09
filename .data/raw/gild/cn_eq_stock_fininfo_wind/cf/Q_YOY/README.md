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

# CF / Q_YOY — 现金流量表单季同比 (Wind schema 视图)

> 导航: [[raw/gild/README|← 聚源]] · [[raw/gild/FIELD_INDEX|字段索引]] · [[raw/gild/cn_eq_stock_fininfo_wind/README|↑ cn_eq_stock_fininfo_wind]]

## 1. 来源 + 命名

源自本视图 `cf/Q` 派生 (`transform = YOY`, depends_on=`fininfo_wind_cf_q`)。
上游聚源 `LC_CashFlowStatementAll` + `LC_STIBCashFlowState` (科创板)。

字段命名/映射规则见 [[raw/gild/cn_eq_stock_fininfo_wind/README|`../../README.md`]] §3。

## 2. 口径

**Q_YOY** = `(Q[t] - Q[t-4]) / abs(Q[t-4])`

- 分母取绝对值, 规避负基数翻转
- 基数为 0 或 NaN 时返回 NaN
- 反映**单季度**同比变化, 适合现金流动量类因子

## 3. 字段

**69 列** = 55 业务 (与 Q 一致, flow_ytd 子集) + 14 元数据/便利列。

完整映射: [`mapping.yaml`](../../../../../data/pipeline/sources/gild/cn_eq_stock_fininfo_wind/mapping.yaml) `reports.cf`。

## 4. 主键 + PIT

`(secucode, enddate, infopubldate)` — 保留 `bulletintype` ∈ {20, 10, 70}。

> 🚨 **未去重**, 必须按 `infopubldate <= signal_date` 过滤防前视偏差。

## 5. PIT 使用

```python
df = pd.read_parquet('.data/raw/gild/cn_eq_stock_fininfo_wind/cf/Q_YOY/2024.parquet')
df_at_d = (df[df['infopubldate'] <= signal_date]
           .sort_values('infopubldate')
           .drop_duplicates(['secucode', 'enddate'], keep='last'))
```

## 6. 存储

- 路径: `.data/raw/gild/cn_eq_stock_fininfo_wind/cf/Q_YOY/{year}.parquet`
- 年份: 1999-2026 (28 个), 2024 shape ≈ (20683, 69)

## 7. 限制

- 仅合并报表; 母公司读 `cn_eq_stock_fininfo/cf/Q_YOY/`
- 单季差分对历史修正高度敏感, 上游 Q 修正 → 同期 Q_YOY 联动重算
- 列数少于 MRQ_YOY (101 → 69), 剔除 balance 类
