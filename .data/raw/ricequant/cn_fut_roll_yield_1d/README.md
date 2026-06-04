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

# cn_fut_roll_yield_1d — 期货展期收益率

> 导航: [[raw/ricequant/README|← 米筐]] · [[raw/ricequant/FIELD_INDEX|字段索引]]

## 数据来源

米筐 RQData，调用接口：

```python
rqdatac.futures.get_roll_yield(
    underlying_symbol, start_date, end_date
)
```

## 用途

期货品种近月合约与远月合约之间的展期收益率（roll yield），衡量持有期货仓位因合约切换产生的额外收益或成本。可用于商品 carry 策略构建、期限结构分析（正向/反向市场判断）、carry_cta 等策略信号生成。

## 字段定义

| 字段名 | 类型 | 中文说明 |
|--------|------|---------|
| secu_code | object | 参考合约代码（主键之一，通常为近月主力） |
| date | datetime64 | 交易日期（主键之一） |
| underlying_symbol | object | 品种代码（如 "CU"、"RB"） |
| from_contract | object | 近月合约代码 |
| to_contract | object | 远月合约代码 |
| yield | float64 | 展期收益率（原始，非年化） |
| annualized_yield | float64 | 年化展期收益率（按自然日年化） |
| annualized_yield_trading | float64 | 年化展期收益率（按交易日年化） |

## 主键

`(secu_code, date)` — 参考合约代码 + 交易日期联合唯一。

## 已知限制

- 展期收益率定义为 `(近月价格 - 远月价格) / 远月价格 / 月差`，正值表示 backwardation（反向市场）
- `yield` 字段名为 Python 保留关键字，用 `df['yield']` 访问时无语法问题，但需注意避免直接 `import` 冲突
- 年化方式（自然日 vs 交易日）在不同策略中对结果影响显著，使用前需确认口径
- 近月/远月合约定义为米筐规则，换月时序与主力切换不完全同步

## 使用示例

```python
import rqdatac
rqdatac.init()

# 拉取铜的展期收益率，用于 carry 策略
df = rqdatac.futures.get_roll_yield(
    underlying_symbol='CU',
    start_date='2020-01-01',
    end_date='2024-12-31'
)
# 注意 yield 是保留字，用字符串索引
print(df[['from_contract', 'to_contract', 'yield', 'annualized_yield']].head(10))
```
