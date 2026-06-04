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

# cn_fut_warehouse — 期货仓单数据

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_warehouse_stocks(
    underlying_symbol, start_date, end_date
)
```

## 用途

各期货品种在交易所注册的仓单数量及可交割量，反映现货供应端库存状况。可用于供需基本面分析、基差预测、仓单驱动的趋势/反转信号构建、现货-期货套利策略等场景。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 合约代码（主键之一） |
| date | datetime64 | 公告日期（主键之一） |
| underlying_symbol | object | 品种代码（如 "CU"、"AL"） |
| exchange | object | 交易所代码 |
| on_warrant | float64 | 仓单数量（注册仓单总量） |
| effective_forecast | float64 | 有效预报量（计划入库待注册） |
| deliverable | float64 | 可交割量 |
| warrant_units | object | 仓单单位（如 "吨"、"千克"） |
| contract_multiplier | object | 合约乘数（此处为字符串描述，非数值） |

## 主键

`(secu_code, date)` — 合约代码 + 公告日期联合唯一。

## 已知限制

- 共 2 个分片文件，品种覆盖有限（主要为金属类：铜、铝、锌、铅、镍、锡等）
- 仓单数据更新频率为每日收盘后，部分品种仅工作日更新
- `contract_multiplier` 字段类型为 object（字符串），不可直接用于数值计算，需与 `cn_fut_multiplier` 关联
- `effective_forecast` 和 `deliverable` 字段在部分品种/日期可能为空（交易所未公布）
- 农产品（玉米、豆粕等）及能化品种通常无仓单数据，不在覆盖范围内

## 使用示例

```python
import rqdatac
rqdatac.init()

# 拉取铜的仓单变化，分析库存趋势
df = rqdatac.futures.get_warehouse_stocks(
    underlying_symbol='CU',
    start_date='2023-01-01',
    end_date='2024-12-31'
)
print(df[['date', 'on_warrant', 'effective_forecast', 'deliverable', 'warrant_units']].tail(20))

# 计算仓单周变化（供应端信号）
df = df.sort_values('date')
df['warrant_chg'] = df['on_warrant'].diff()
```
