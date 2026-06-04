---
matrix_schema:
  symbol_col: secu_code
  form: OV
  field_roles:
    symbol: secu_code
---

# cn_opt_property — 期权合约属性

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.options.get_contract_property(codes)
```

## 用途

描述期权合约的静态属性信息，包括产品名称、合约标识、合约乘数和行权价等。可用于期权合约筛选、行权价分层分析、合约信息关联补全等场景。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 期权合约代码（主键之一） |
| trading_date | datetime64 | 交易日（主键之一） |
| product_name | object | 产品名称（如"上证50ETF期权"） |
| symbol | object | 合约标识（交易所可读合约简称） |
| contract_multiplier | float64 | 合约乘数（每张合约对应的标的份数） |
| strike_price | float64 | 行权价（执行价格，元） |

## 主键

`(secu_code, trading_date)` — 合约代码 + 交易日联合唯一。

## 已知限制

- 以快照方式存储（`data.parquet`），单文件无分片
- 合约属性以交易日为粒度记录，同一合约可能存在多条记录（因调整等原因）
- 不包含到期日、期权类型（认购/认沽）等信息，需与 `cn_opt_instrument` 关联获取

## 使用示例

```python
import pandas as pd

df = pd.read_parquet(
    '.cache/ricequant/cn_opt_property/data.parquet'
)

# 筛选行权价在某范围内的合约
filtered = df[df['strike_price'].between(2.8, 3.2)]
print(filtered[['secu_code', 'symbol', 'strike_price', 'contract_multiplier']])
```
