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

# cn_fut_exchange_daily — 期货交易所日行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_exchange_daily(contract_code)
```

## 用途

各期货交易所（上期所、大商所、郑商所、中金所等）发布的合约级日行情，覆盖所有上市合约而非仅主力。可用于全市场合约行情分析、跨期价差建模、持仓量结构研究、主力合约自定义识别等场景。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 合约代码（主键之一，含月份，如 "RB2410.XSGE"） |
| date | datetime64 | 交易日期（主键之一） |
| open | float64 | 开盘价 |
| high | float64 | 最高价 |
| low | float64 | 最低价 |
| close | float64 | 收盘价 |
| settlement | float64 | 结算价 |
| prev_settlement | float64 | 前结算价 |
| total_turnover | float64 | 成交额（元） |
| volume | float64 | 成交量（手） |
| open_interest | float64 | 持仓量（手） |

## 主键

`(secu_code, date)` — 合约代码 + 交易日期联合唯一。

## 已知限制

- 本数据集覆盖全部合约（含非主力），数据量显著大于 `cn_fut_dominant_quote_1d`
- 不包含 `limit_up` / `limit_down` 字段，如需涨跌停价需与 `cn_fut_trading_params` 关联
- 退市合约在退市后不再更新，但历史行情保留
- 郑商所部分品种价格单位与其他交易所存在差异（如棉花，注意合约乘数）

## 使用示例

```python
import rqdatac
rqdatac.init()

# 拉取铁矿石某合约完整历史行情
df = rqdatac.futures.get_exchange_daily('I2409.XDCE')
print(df[['open', 'close', 'settlement', 'volume', 'open_interest']].tail(20))
```
