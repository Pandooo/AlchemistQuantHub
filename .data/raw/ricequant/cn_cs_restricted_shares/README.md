---
matrix_schema:
  ann_date_col: info_date
  biz_date_col: relieve_date
  symbol_col: secu_code
  form: OTV
  field_roles:
    ann_date: info_date
    biz_date: relieve_date
    symbol: secu_code
    value: relieve_shares
  value_col: relieve_shares
  state_semantics: restricted_share_unlock_event
---

# cn_cs_restricted_shares — A股限售股解禁

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_restricted_shares(codes, start_date, end_date)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/stock-mod

## 用途
记录A股限售股（包括IPO股东锁定股、定增限售股等）的解禁计划，包括解禁日期、解禁股东性质、解禁股数等，是构建解禁压力因子、预测大股东减持行为的重要数据源。

## 数据概况
- **覆盖范围**: 全A股，22个年份文件
- **分区**: 按年 ({year}.parquet)
- **主键**: `(secu_code, date, shareholder_name)`

## 目录结构
```
cn_cs_restricted_shares/
├── README.md
├── 200x.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码（米筐格式，如 "000001.XSHE"） |
| date | datetime64 | 公告日期（信息披露日） |
| relieve_date | datetime64 | 解禁日期（限售股可上市流通日） |
| shareholder_name | object | 股东名称 |
| shareholder_attr | object | 股东属性（国有/民营/外资/机构等） |
| relieve_shares | float64 | 计划解禁股数（股） |
| auctual_relieve_shares | float64 | 实际解禁股数（股，注：字段名含原始拼写错误） |
| reason | object | 解禁原因（IPO满一年/定增锁定期届满等） |

## 主键
`(secu_code, date, shareholder_name)` — 同一日期可能有多位股东同时解禁，以股东名称区分。

## 已知限制
- `auctual_relieve_shares` 字段名为米筐原始拼写，实为 "actual"，使用时注意字段名
- `relieve_shares` 与 `auctual_relieve_shares` 可能存在差异（部分股东提前锁定延期）
- `date`（公告日）通常早于 `relieve_date`（解禁日），构建因子时应以 `relieve_date` 为事件日

## 使用示例
```python
import rqdatac
import pandas as pd

rqdatac.init()

# 获取限售股解禁数据
df = rqdatac.get_restricted_shares(
    codes=["000001.XSHE", "300750.XSHE"],
    start_date="2023-01-01",
    end_date="2023-12-31"
)

# 读取本地缓存
df = pd.read_parquet(".cache/ricequant/cn_cs_restricted_shares/2023.parquet")

# 按解禁日统计解禁压力（按解禁日分组）
pressure = df.groupby("relieve_date")["relieve_shares"].sum()
```
