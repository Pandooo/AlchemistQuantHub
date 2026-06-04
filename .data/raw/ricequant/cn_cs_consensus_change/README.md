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

# cn_cs_consensus_change — 一致预期评级调整

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据说明

- **来源**: 米筐 RQData `consensus.get_security_change()`
- **内容**: 分析师对个股评级的调整记录（上调/下调/维持等）
- **频率**: 事件驱动
- **用途**: 分析师情绪变化、事件驱动策略

## 数据概况

按年分区:

```
cn_cs_consensus_change/
├── 2022.parquet
└── 2023.parquet  (部分)
```

共 2 个文件，约 76 KB。2010-2021 年 API 返回 0 行（可能试用限制或数据起始晚）。

## 字段定义

| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | string | 证券代码 (项目标准格式) |
| date | datetime | 评级调整日期 |
| stat_period | string | 统计周期 (Year1/Mon1/Mon3 等) |
| institute | string | 研究机构名称 |
| adjust_classification | int64 | 调整分类代码 |

## 主键

`(secu_code, date, stat_period, institute)` — 同一机构同日可对同一股票发布不同周期的评级调整。

## 已知限制

- 试用账号仅 2022 年有数据，2010-2021 年全部返回空
- 2023 年数据因配额中断仅拉取部分
- `adjust_classification` 为整数编码，具体含义需参考米筐文档

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cs_consensus_change/")
# 筛选某股票的评级变动
stock = df[df["secu_code"] == "000001.SZ"]
print(stock.sort_values("date"))
```
