---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_cs_dividend — A股分红记录

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_dividend()`

## 用途
记录 A 股历史分红派息事件，包含公告日、除权日、发放日及送转比例，用于股息率计算、复权因子构建及事件驱动研究。

## 数据概况

按年分区，每年一个 parquet 文件:

```
cn_cs_dividend/
├── 1991.parquet
├── 1992.parquet
├── ...
└── 2026.parquet
```

共 36 个文件，总计约 1 MB。

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 证券代码 |
| declaration_announcement_date | datetime64 | 公告日 |
| dividend_cash_before_tax | float64 | 每股税前现金红利（元） |
| book_closure_date | datetime64 | 股权登记日 |
| ex_dividend_date | datetime64 | 除权除息日 |
| payable_date | datetime64 | 红利发放日 |
| round_lot | float64 | 送转股比例（每 10 股） |
| advance_date | datetime64 | 预案公告日 |
| quarter | object | 分红所属季度 |

## 主键
`(secu_code, ex_dividend_date)`

## 已知限制
- 覆盖范围：共 36 个文件
- API 以单只股票为粒度调用：`get_dividend(order_book_id)`

## 使用示例
```python
import rqdatac
rqdatac.init()

df = rqdatac.get_dividend('000001.XSHE')
```
