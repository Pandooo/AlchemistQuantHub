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

# cn_fut_dominant_quote_1d — 期货主力合约日线行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_dominant_price(
    underlying_symbol, start_date, end_date
)
```

## 用途

各期货品种主力合约的日度连续行情，已按品种拼接为连续序列。可用于期货趋势策略回测、跨品种动量/基差分析、商品指数构建等场景。主力合约定义通常为持仓量最大的合约。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 主力合约代码（主键之一，随换月变化） |
| date | datetime64 | 交易日期（主键之一） |
| underlying_symbol | object | 品种代码（如 "RB"、"IF"） |
| dominant_id | object | 当日主力合约代码 |
| open | float64 | 开盘价 |
| high | float64 | 最高价 |
| low | float64 | 最低价 |
| close | float64 | 收盘价 |
| prev_close | float64 | 前收盘价 |
| settlement | float64 | 结算价 |
| prev_settlement | float64 | 前结算价 |
| total_turnover | int64 | 成交额（元） |
| volume | float64 | 成交量（手） |
| open_interest | float64 | 持仓量（手） |
| limit_up | float64 | 涨停价 |
| limit_down | float64 | 跌停价 |
| day_session_open | float64 | 日盘开盘价 |

## 主键

`(secu_code, date)` — 主力合约代码 + 交易日期联合唯一。

## 已知限制

- 主力合约为米筐自定义规则（持仓量最大），不同数据源主力切换日期可能存在差异
- 换月时 `secu_code` 发生跳变，价格序列未做复权处理；如需复权请配合 `cn_fut_ex_factor` 使用
- `total_turnover` 为 int64，部分品种极端情况可能溢出（实测概率极低）
- 夜盘品种 `day_session_open` 与 `open` 可能不同

## 使用示例

```python
import rqdatac
rqdatac.init()

# 拉取螺纹钢主力合约日线
df = rqdatac.futures.get_dominant_price(
    underlying_symbol='RB',
    start_date='2023-01-01',
    end_date='2024-12-31'
)
print(df[['dominant_id', 'open', 'close', 'volume', 'open_interest']].head())
```
