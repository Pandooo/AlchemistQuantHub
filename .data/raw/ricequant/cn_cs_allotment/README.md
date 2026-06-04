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

# cn_cs_allotment — A股配股

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_allotment(codes, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途
记录A股上市公司配股事件，包括配股比例、配股价格、除权日等关键节点，可用于事件驱动研究、历史复权验证及再融资行为分析。

## 数据概况
- **覆盖范围**: 全A股，20个年份文件
- **分区**: 按年 ({year}.parquet)
- **主键**: `(secu_code, date)`

## 目录结构
```
cn_cs_allotment/
├── README.md
├── 200x.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime64 | 配股公告日期 |
| proportion | float64 | 配股比例（每10股可配新股数） |
| allotted_proportion | object | 实际配售比例（字符串，含百分比） |
| allotted_shares | object | 实际配售股数（字符串） |
| allotment_price | object | 配股价格（字符串，元/股） |
| book_closure_date | object | 股权登记日（字符串日期） |
| ex_right_date | object | 除权日（字符串日期） |

## 主键
`(secu_code, date)` — 同一股票同一日期原则上只有一条配股记录。

## 已知限制
- `allotted_proportion`、`allotted_shares`、`allotment_price`、`book_closure_date`、`ex_right_date` 均为 object 类型，使用前需转换为数值/日期类型
- 未认购完的配股，`allotted_proportion` 会低于 `proportion` 对应的理论上限

## 使用示例
```python
import rqdatac
import pandas as pd

rqdatac.init()

# 获取配股数据
df = rqdatac.get_allotment(
    codes=["000001.XSHE"],
    start_date="2010-01-01",
    end_date="2023-12-31"
)

# 读取本地缓存
df = pd.read_parquet(".cache/ricequant/cn_cs_allotment/2023.parquet")
```
