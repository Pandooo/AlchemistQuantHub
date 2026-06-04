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

# cn_cb_suspended — 可转债停牌状态

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **提供商**: 米筐 RQData
- **API**: `rqdatac.convertible.is_suspended()`
- **用途**: 记录可转债逐日停牌状态，可用于可交易性过滤、转债策略回测停牌约束、异常交易日排查。
- **接入方式**: `auto-data:ricequant` → `data/pipeline/sources/ricequant/cli.py` 按年落盘
- **下游**: 如需进入因子/策略消费，先通过 matrix-build 转为 `.data/matrix` 后使用。

## 数据概况

- **覆盖范围**: 2010~2026
- **总行数**: 7,361
- **总大小**: 约 0.06 MB
- **分区**: 按年 `{year}.parquet`，共 17 个文件
- **校验**: `ricequant verify cn_cb_suspended` 通过

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime64[ns] | 停牌日期 |
| secu_code | object | 可转债代码，项目标准格式 |

## 主键

`(secu_code, date)`

## 已知限制

- 该数据集只保存停牌为 True 的行；没有记录的 `(secu_code, date)` 默认应视为未停牌。
- 原配置曾使用股票 API `is_suspended`，会被米筐忽略为非 CS 标的；现已改为 `convertible.is_suspended`。
- 本 raw 尚未自动转 matrix；消费前必须通过 matrix-build 落成 PIT matrix。
