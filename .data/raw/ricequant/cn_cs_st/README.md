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

# cn_cs_st — A股ST状态

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.is_st_stock()`

## 用途
记录 A 股每日 ST/*ST 标记，用于回测股票池过滤、风险控制及 ST 事件研究。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_st/
├── 2005.parquet
├── 2006.parquet
├── ...
└── 2026.parquet
```

共 22 个文件，总计约 0.2 MB（仅含 ST 标记记录，文件极小）。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| date | datetime64 | 日期 |
| secu_code | object | 证券代码 |

## 主键
`(secu_code, date)`

## 已知限制
- 覆盖范围：共 22 个年度文件
- **仅包含 ST 标记记录**：不在表中即表示该股票当日非 ST 状态
- 原始 API 返回宽表（日期×股票），经 wide→long 转换后仅保留值为 `True` 的行

## 使用示例
```python
import rqdatac
rqdatac.init()

# 返回宽表，True 表示当日为 ST 状态
df = rqdatac.is_st_stock(
    order_book_ids=['000001.XSHE', '600000.XSHG'],
    start_date='2020-01-01',
    end_date='2020-12-31'
)
```
