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

# cn_cb_close_price_1d — 可转债净价/全价

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

- **API**: `rqdatac.convertible.get_close_price(order_book_id)`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible.html#get_close_price

## 用途

提供可转债的日度净价与全价序列，是可转债定价、溢价率计算、波动率估算的基础数据。可用于：

- 计算转股溢价率（需配合 `cn_cb_conversion_price`）
- 构建可转债日度收益率序列
- 净价与全价差异分析（应计利息拆解）

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `secu_code` | object | 转债代码（项目标准格式，如 `113050.SH`） |
| `date` | datetime64 | 交易日期 |
| `clean_price` | float64 | 净价（不含应计利息，元） |
| `dirty_price` | float64 | 全价（含应计利息，元） |

## 主键

`(secu_code, date)`

## 已知限制

- 按年份分片存储，文件名为 `{year}.parquet`（如 `2026.parquet`）
- 当前仅拉取了 2026 年数据，历史年份尚未覆盖（Phase 4 待续）
- 净价为交易所实际成交净价，非理论定价；全价 = 净价 + 应计利息
- 退市或到期的可转债不再更新

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(".cache/ricequant/cn_cb_close_price_1d/2026.parquet")

# 查看某只转债的净价/全价走势
cb = df[df["secu_code"] == "113050.SH"].sort_values("date")
print(cb[["date", "clean_price", "dirty_price"]])

# 计算日收益率（基于净价）
cb["ret"] = cb["clean_price"].pct_change()
```
