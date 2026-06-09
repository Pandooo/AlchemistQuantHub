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

# cn_opt_quote_1d — 期权日线行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.get_price(codes, frequency='1d', type='Option', start_date=..., end_date=...)
```

## 用途

A股及港股期权合约的日度行情数据，覆盖上交所、深交所期权品种（50ETF期权、300ETF期权等）。可用于期权定价分析、隐含波动率计算、期权策略回测等场景。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 期权合约代码（主键之一） |
| date | datetime64 | 交易日期（主键之一） |
| open | float64 | 开盘价 |
| high | float64 | 最高价 |
| low | float64 | 最低价 |
| close | float64 | 收盘价 |
| prev_close | float64 | 前收盘价 |
| settlement | float64 | 结算价 |
| prev_settlement | float64 | 前结算价 |
| total_turnover | float64 | 成交额（元） |
| volume | float64 | 成交量（张） |
| open_interest | float64 | 持仓量（张） |
| strike_price | float64 | 行权价 |
| contract_multiplier | float64 | 合约乘数 |
| day_session_open | float64 | 日盘开盘价 |
| limit_up | float64 | 涨停价 |
| limit_down | float64 | 跌停价 |

## 主键

`(secu_code, date)` — 期权合约代码 + 交易日期联合唯一。

## 已知限制

- 数据覆盖 2015 年至 2026 年，共 12 个分片文件
- 仅包含上市期权合约的日线行情，退市合约历史数据保留
- `day_session_open` 对仅有夜盘的合约可能为空
- 港股期权数据可能存在部分缺失

## 使用示例

```python
import rqdatac
rqdatac.init()

# 拉取 50ETF 期权某一合约日线行情
df = rqdatac.get_price(
    ['10004888.XSHG'],
    start_date='2024-01-01',
    end_date='2024-06-30',
    frequency='1d',
    fields=['open', 'close', 'settlement', 'volume', 'open_interest']
)
```
