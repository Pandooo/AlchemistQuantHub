# cn_eq_stock_capflow_1d — 个股交易资金流向日频

## 概述

从聚源 `QT_TradingCapitalFlow` (table_id=21) 搬运 A 股个股每日资金流向数据，
原表按单笔金额档次 (ValueRange 1~4) 行式存储，导出时用 Oracle 条件聚合展宽为宽表格式。

- **数据范围**: 2008-09-25 至今，日更新
- **覆盖范围**: 沪深京全市场 A 股（含科创板、北交所）
- **缓存路径**: `.cache/gild/cn_eq_stock_capflow_1d/{year}.parquet`
- **主键**: (secu_code, trading_day)

## 使用场景

主要用于 **multidim_timing 策略 dim2 资金面维度**：

```
个股资金流 × 指数成分权重 (cn_eq_index_weight) → 指数级资金流信号
```

具体：
1. 读取 `cn_eq_index_weight` 中目标指数的成分股权重 (weight 字段)
2. 读取本表对应日期的个股超大单/大单净流入
3. 按权重加权求和 → 指数资金流信号

## 搬运流程

```bash
# 1. 在聚源授权环境 (Oracle 可达)
python3 gild_export.py --only stock_capflow_1d --year-start 2009

# 2. 邮件搬运 gild_packages/

# 3. 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 4. 验证
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli validate

# 5. 查看状态
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_capflow_1d.cli status
```

## 字段详情

见 `FIELD_INDEX.md`

## SQL 说明

SQL 设计要点：
- Oracle 条件聚合 (`SUM(CASE WHEN ValueRange=N THEN col END)`) 替代 PIVOT，
  兼容性更好（Oracle 11g/12c 均可）
- `QuoteType=1` 过滤 Level1 行情
- `SecuCategory=1, SecuMarket IN(83,90,81)` 覆盖 A 股全市场（含北交所）
- 按年 `EXTRACT(YEAR FROM TradingDate) = :year` 分批导出

## 已知限制

- 不含融资融券余额、港通持股等字段（与 Index_CapitalFlow 的主要差异）
- 北交所数据: 2021-11-15 前无
- 不含大宗交易资金流
