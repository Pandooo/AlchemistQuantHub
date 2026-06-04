---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: date
    biz_date: date
    symbol: secu_code
---

# cn_cs_factor_all_1d — 米筐 A股 get_factor 全量因子日频落地

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]
> 下游: [[matrix/catalog|matrix catalog]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(codes, factors, start_date, end_date, expect_df=True)`
- **字段全集**: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]
- **因子总数**: 13,482
- **生成时间**: 2026-06-02T18:15:09

## 分区结构

全量字段过宽，按字段 chunk + 年度分区落盘:

```text
cn_cs_factor_all_1d/
├── manifest.json
├── chunk_0000/{year}.parquet
├── chunk_0001/{year}.parquet
└── ...
```

- **chunk 数**: 540
- **每个 chunk 字段数**: 25
- **每批代码数**: 200
- **年度下载顺序**: 2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016, 2015, 2014, 2013, 2012, 2011, 2010
- **主键**: `(secu_code, date)`

## 使用约束

这是 raw 层全量落地，不可被因子、策略或 Web 直接消费。需要使用时，先根据 `manifest.json` 定位字段所在 chunk，再通过 matrix-build 转成具体 matrix。

