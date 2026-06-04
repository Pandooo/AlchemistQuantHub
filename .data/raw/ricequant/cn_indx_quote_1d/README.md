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

# cn_indx_quote_1d — 指数日线行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源（API）

```python
rqdatac.get_price(
    order_book_ids=codes,
    frequency="1d",
    fields=["open", "high", "low", "close", "volume", "total_turnover", "prev_close"],
    # 需指定 type="INDX" 或传入指数代码
)
```

参数说明：
- `codes`：指数代码列表，如 `["000300.XSHG", "000905.XSHG"]`
- `frequency`：`"1d"` 日线
- `start_date` / `end_date`：日期范围

## 用途

- 计算基准收益率，用于策略超额收益（Alpha）计算
- 行业轮动/大类资产配置中的择时信号输入
- 构建指数动量、波动率等技术因子
- 回测时的对标指数净值序列

## 字段定义

| 字段名 | 类型 | 说明 |
|--------|------|------|
| secu_code | object | 指数代码（米筐格式） |
| date | datetime64 | 交易日期 |
| prev_close | float64 | 前收盘价（点） |
| open | float64 | 开盘价（点） |
| high | float64 | 最高价（点） |
| low | float64 | 最低价（点） |
| close | float64 | 收盘价（点） |
| volume | float64 | 成交量（手） |
| total_turnover | float64 | 成交额（元） |

## 主键

`(secu_code, date)`

## 已知限制

- 22 个 parquet 文件按年份分片存储
- 指数无复权概念，价格为点位，不需要复权处理
- `volume` 和 `total_turnover` 对于上证综指等综合指数含义为成分股合计，口径与个股不同
- 节假日停市日期不含记录，需结合 [[raw/ricequant/trading_calendar/README|trading_calendar]] 对齐交易日
- 未涵盖行业指数（中证行业指数等），如需行业指数行情需单独拉取

## 使用示例

```python
import rqdatac
import pandas as pd
rqdatac.init()

df = rqdatac.get_price(
    order_book_ids=["000300.XSHG", "000905.XSHG"],
    start_date="2020-01-01",
    end_date="2024-12-31",
    frequency="1d",
    fields=["open", "high", "low", "close", "total_turnover", "prev_close"],
)
# 计算日收益率
df["daily_return"] = df["close"] / df["prev_close"] - 1
print(df[["secu_code", "date", "close", "daily_return"]].tail(10))

# 从本地缓存加载（已落库）
import pyarrow.parquet as pq
local_df = pq.read_table(
    "/path/to/.cache/ricequant/cn_indx_quote_1d"
).to_pandas()
hs300 = local_df[local_df["secu_code"] == "000300.XSHG"].sort_values("date")
print(hs300.tail())
```
