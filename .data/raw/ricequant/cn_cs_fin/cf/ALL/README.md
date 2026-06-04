---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: quarter
  symbol_col: secu_code
  form: OTV
  biz_date_is_quarter: true
  field_roles:
    ann_date: info_date
    biz_date: quarter
    symbol: secu_code
---

# cn_cs_fin/cf/ALL — A 股现金流量表 (全版本 PIT)

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_fin/README|↑ cn_cs_fin]] · [[raw/ricequant/cn_cs_fin/FIELD_INDEX|财务字段索引]]

现金流量表所有历史披露版本, 严格 PIT。含 FCFF/FCFE 衍生字段。

## 1. 数据来源

| 项 | 值 |
|---|---|
| 数据源 | 米筐 RQData |
| API | `rqdatac.get_pit_financials_ex(statements="all")` |

## 2. 覆盖范围

| 维度 | 范围 |
|---|---|
| 市场 | A 股全市场 (含科创板/北交所) |
| 时间 | 2005-2026 |
| 频率 | 季报级 |

## 3. 数据组织形式

OTV `(secu_code, quarter, info_date)` — PIT 多版本, 按 quarter 年份分区 `{YYYY}.parquet`。

## 4. 主键与唯一性

业务主键: `(secu_code, quarter, info_date)`

## 5. 注意事项

1. 严格 PIT, 同 bs/ALL。
2. 含 FCFF/FCFE: FCFF = OCF-CapEx (不加回利息, 同聚源口径, 实质接近 FCFE)。
3. 含折旧摊销分项: fixed_asset_depreciation, intangible_asset_amortization 等。
4. 不含聚源补充资料段 (净利润调节法 40+ 列)。

## 6. 数据量速览

| 指标 | 值 |
|---|---|
| 列数 | 79 |
| 单年行数 (2025) | 30,391 |
| 年文件数 | 22 |
