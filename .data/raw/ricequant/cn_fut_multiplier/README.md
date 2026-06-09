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

# cn_fut_multiplier — 期货合约乘数

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_contract_multiplier(underlying_symbol)
```

## 用途

各期货品种的合约乘数（每手对应的标的数量），是计算合约名义价值、保证金、头寸规模等的基础参数。可用于组合价值标准化、多品种资金容量计算、手续费精确建模等场景。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 合约代码（主键之一） |
| date | datetime64 | 生效日期（主键之一） |
| underlying_symbol | object | 品种代码（如 "IF"、"AU"） |
| exchange | object | 交易所代码（如 "XSGE"、"XDCE"） |
| contract_multiplier | float64 | 合约乘数（每手标的数量，单位随品种不同） |

## 主键

`(secu_code, date)` — 合约代码 + 生效日期联合唯一。

## 已知限制

- 共 27 个分片文件，按品种拆分存储
- 合约乘数通常为静态值，历史上极少调整；`date` 维度主要用于记录调整历史
- 合约乘数单位因品种而异（如 IF 为 300 元/点，RB 为 10 吨/手），使用时须结合价格单位
- 不含最小变动价位（tick size）信息，如需请查 `cn_fut_trading_params`

## 使用示例

```python
import rqdatac
rqdatac.init()

# 获取所有股指期货品种乘数
df = rqdatac.futures.get_contract_multiplier('IF')
print(df[['underlying_symbol', 'exchange', 'contract_multiplier']].drop_duplicates())

# 批量读取本地缓存
import pandas as pd, glob
files = glob.glob('.cache/ricequant/cn_fut_multiplier/*.parquet')
multipliers = pd.concat([pd.read_parquet(f) for f in files])
```
