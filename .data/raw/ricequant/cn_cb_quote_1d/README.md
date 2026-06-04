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

# cn_cb_quote_1d — 可转债日线行情

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源
- **提供商**: 米筐 RQData
- **API**: `rqdatac.get_price(codes, frequency='1d', adjust_type='none')`
- **官方文档**: https://www.ricequant.com/doc/rqdata/python/convertible-bond

## 用途
可转债每日 OHLCV 行情，含涨跌停价格，适用于可转债量化策略的价格信号构建、动量/反转因子计算、以及与股票/正股行情的联动分析。

## 数据概况
- **覆盖范围**: 2010 年至今 (17 个年度分区文件)
- **分区**: 按年分区，文件名格式 `{year}.parquet`
- **主键**: `(secu_code, date)`

## 目录结构
```
cn_cb_quote_1d/
├── README.md
├── 2010.parquet
├── 2011.parquet
├── ...
└── 2026.parquet
```

## 字段定义
| 字段 | 类型 | 说明 |
|------|------|------|
| secu_code | object | 可转债代码，如 `113050.XSHG` |
| date | datetime64 | 交易日期 |
| open | float64 | 开盘价 |
| high | float64 | 最高价 |
| low | float64 | 最低价 |
| close | float64 | 收盘价 |
| prev_close | float64 | 前收盘价 |
| volume | float64 | 成交量（手） |
| total_turnover | float64 | 成交金额（元） |
| num_trades | float64 | 成交笔数 |
| limit_up | float64 | 涨停价 |
| limit_down | float64 | 跌停价 |

## 主键
`(secu_code, date)` — 每只可转债每个交易日唯一一条记录。

## 已知限制
- `adjust_type='none'` 表示不复权，价格为原始价格；若需含息全价行情，请配合 `cn_cb_close_price_1d` 中的 `dirty_price`
- 部分老券上市首日数据可能缺失
- 该数据集不含可转债特有指标（转股溢价率、纯债价值等），需结合 `cn_cb_indicators_1d`

## 使用示例
```python
import pandas as pd

df = pd.read_parquet(
    "/path/to/.cache/ricequant/cn_cb_quote_1d/2024.parquet"
)
# 筛选单只可转债
bond = df[df["secu_code"] == "113050.XSHG"].sort_values("date")
```
