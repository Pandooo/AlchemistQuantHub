# cn_eq_index_capflow_1d — 指数资金流动日频

## 概述

从聚源 `Index_CapitalFlow` (table_id=4219) 搬运境内主要股票指数的每日资金流向、融资融券和港资流向数据。

- **数据范围**: 2010-04-01 至今，日更新
- **目标指数**: 中证全指(000985) / 沪深300(000300) / 中证500(000905) / 中证1000(000852)
- **缓存路径**: `.cache/gild/cn_eq_index_capflow_1d/{year}.parquet`
- **主键**: (index_code, trading_day)

## 搬运流程

```bash
# 远程 (聚源环境)
python3 gild_export.py --only idx_capflow --year-start 2010

# 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 验证
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_index_capflow_1d.cli validate
```

## 用途

- multidim_timing 策略 SPEC §5 "指数资金流 (dim2)" — 超大单/大单净流入比率等资金面指标
- 沪深港通持股变动监控

## 字段详情

见 `FIELD_INDEX.md`

## 已知限制

见 `known_limits.md`
