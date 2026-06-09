---
matrix_schema:
  ann_date_col: date
  biz_date_col: date
  symbol_col: secu_code
  form: OTV
---

# cn_cs_factor_all_1d_chunk1000 — 米筐 A股 get_factor 全量因子日频落地

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]] · [[raw/ricequant/cn_cs_factor/FIELD_INDEX|因子库字段全集]]
> 下游: [[matrix/catalog|matrix catalog]]

## 数据来源

- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_factor(codes, factors, start_date, end_date, expect_df=True)`
- **字段全集**: [[raw/ricequant/cn_cs_factor/FIELD_INDEX|cn_cs_factor FIELD_INDEX]]
- **因子总数**: 13,482
- **生成时间**: 2026-06-06T09:20:28

## 分区结构

全量字段过宽，按字段 chunk + 年度 + 股票代码批次分区落盘，保证每个 stockpart 取到即写入:

```text
cn_cs_factor_all_1d_chunk1000/
├── manifest.json
├── chunk_0000/year=2026/batch_0000.parquet
├── chunk_0000/year=2026/_SUCCESS.json
├── chunk_0001/year=2026/batch_0000.parquet
└── ...
```

- **chunk 数**: 14
- **每个 chunk 字段数**: 1000
- **每批代码数**: 200
- **并行进程数**: 4
- **股票池口径**: 2005~2025 使用当年 12 月 31 日已上市 A 股 (`listed_date <= 12-31` 且 `de_listed_date` 为空或 `>= 12-31`); 2026 使用运行日最新已上市 A 股
- **年度下载顺序**: 2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016, 2015, 2014, 2013, 2012, 2011, 2010, 2009, 2008, 2007, 2006, 2005
- **主键**: `(secu_code, date)`

## 固定运维入口

本数据集后续只使用本目录脚本补历史 stockpart:

```bash
.venv/bin/python3 .data/raw/ricequant/cn_cs_factor_all_1d_chunk1000/backfill_history.py
```

硬约束:

- 只处理 `cn_cs_factor_all_1d_chunk1000`
- 默认年份固定为 `2026 -> 2005` 倒序
- 只补缺失 `batch_*.parquet`; 已有完整 `_SUCCESS.json` 的 `chunk/year` 直接跳过
- 旧版 `_SUCCESS.json` 若缺少新脚本元数据或 `code_count` 不一致，脚本只读校验现有 parquet 覆盖当年目标股票池后才跳过
- 缺失 stockpart 一律按整年 `YYYY-01-01` 到锚点日拉取
- 不实现 `max(date)+1`、不做日期增量刷新、不调用 skill 或通用 pipeline
- 不删除已有 parquet 文件

## 使用约束

这是 raw 层全量落地，不可被因子、策略或 Web 直接消费。需要使用时，先根据 `manifest.json` 定位字段所在 chunk，再按年度读取该 chunk 下的 batch parquet，并通过 `/auto-data:matrix` 或 `python -m quant_core.data.matrix build` 转成具体 matrix。
